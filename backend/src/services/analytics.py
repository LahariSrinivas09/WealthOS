"""Quantitative financial analytics and portfolio performance computation."""

import hashlib
from decimal import Decimal
from typing import Any, Dict, List, Optional
import numpy as np
from sqlalchemy.orm import Session

from backend.src.core.decimal_utils import ZERO, q_money, q_qty
from backend.src.database.orm import (
    ClientORM,
    ComplianceDecisionORM,
    PortfolioMonthlySnapshotORM,
    PortfolioORM,
    SimulationRunORM,
    TransactionORM,
)
from backend.src.models.domain import AssetClass, ComplianceStatus, MarketConditionSnapshot
from backend.src.services.portfolio_engine import PortfolioEngine


class AnalyticsService:
    """Computes genuine financial metrics (Sharpe, max drawdown, turnover, VaR, aggregate AUM)."""

    def __init__(self, risk_free_annual_rate: float = 0.035) -> None:
        self.risk_free_annual_rate = risk_free_annual_rate
        self.portfolio_engine = PortfolioEngine()

    @staticmethod
    def compute_series_metrics(
        values: List[float],
        risk_free_annual: float = 0.035,
    ) -> Dict[str, float]:
        """Compute total return, annualized return, volatility, Sharpe ratio, and max drawdown from monthly values."""
        if len(values) < 2 or values[0] <= 0:
            return {
                "total_return_pct": 0.0,
                "annualized_return_pct": 0.0,
                "annualized_volatility_pct": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown_pct": 0.0,
            }

        arr = np.array(values, dtype=float)
        total_ret = (arr[-1] / arr[0]) - 1.0
        n_months = len(arr) - 1
        ann_ret = (1.0 + total_ret) ** (12.0 / n_months) - 1.0

        monthly_rets = (arr[1:] / arr[:-1]) - 1.0
        if len(monthly_rets) >= 2:
            monthly_vol = float(np.std(monthly_rets, ddof=1))
        else:
            monthly_vol = 0.0
        ann_vol = monthly_vol * float(np.sqrt(12.0))

        rf_monthly = risk_free_annual / 12.0
        excess_monthly = monthly_rets - rf_monthly
        if monthly_vol > 1e-9:
            sharpe = float((np.mean(excess_monthly) / monthly_vol) * np.sqrt(12.0))
        else:
            sharpe = 0.0

        peaks = np.maximum.accumulate(arr)
        drawdowns = (peaks - arr) / np.where(peaks > 0, peaks, 1.0)
        max_dd = float(np.max(drawdowns))

        return {
            "total_return_pct": round(total_ret * 100.0, 4),
            "annualized_return_pct": round(ann_ret * 100.0, 4),
            "annualized_volatility_pct": round(ann_vol * 100.0, 4),
            "sharpe_ratio": round(sharpe, 4),
            "max_drawdown_pct": round(max_dd * 100.0, 4),
        }

    def get_client_performance(
        self,
        db: Session,
        client_id: str,
        current_prices: Dict[AssetClass, Decimal],
        latest_simulation_id: str | None = None,
    ) -> Dict[str, Any]:
        client = db.query(ClientORM).filter(ClientORM.client_id == client_id).first()
        portfolio = db.query(PortfolioORM).filter(PortfolioORM.client_id == client_id).first()
        if client is None or portfolio is None:
            return {}

        snapshot = self.portfolio_engine.build_snapshot(db, client_id, current_prices)

        query = db.query(PortfolioMonthlySnapshotORM).filter(
            PortfolioMonthlySnapshotORM.client_id == client_id
        )
        if latest_simulation_id:
            query = query.filter(PortfolioMonthlySnapshotORM.simulation_id == latest_simulation_id)
        else:
            latest_sim = db.query(SimulationRunORM).order_by(SimulationRunORM.created_at.desc()).first()
            if latest_sim is not None:
                query = query.filter(PortfolioMonthlySnapshotORM.simulation_id == latest_sim.simulation_id)

        snaps = query.order_by(PortfolioMonthlySnapshotORM.month_index.asc()).all()

        if snaps:
            values = [float(s.total_value) for s in snaps]
            monthly_valuations = [
                {
                    "month_index": s.month_index,
                    "total_value": float(s.total_value),
                    "cash_balance": float(s.cash_balance),
                    "monthly_return_pct": s.monthly_return_pct,
                    "cumulative_return_pct": s.cumulative_return_pct,
                    "drawdown_pct": s.drawdown_pct,
                    "portfolio_volatility_pct": s.portfolio_volatility_pct,
                    "allocations": s.allocations,
                }
                for s in snaps
            ]
            last_vol = snaps[-1].portfolio_volatility_pct / 100.0
        else:
            values = [float(client.initial_capital), float(snapshot.total_value)]
            monthly_valuations = [
                {
                    "month_index": 0,
                    "total_value": float(snapshot.total_value),
                    "cash_balance": float(snapshot.cash_balance),
                    "monthly_return_pct": 0.0,
                    "cumulative_return_pct": round(
                        ((float(snapshot.total_value) / float(client.initial_capital)) - 1.0) * 100.0, 4
                    ),
                    "drawdown_pct": 0.0,
                    "portfolio_volatility_pct": 0.0,
                    "allocations": {k.value: float(v) for k, v in snapshot.allocations.items()},
                }
            ]
            last_vol = 0.0

        metrics = self.compute_series_metrics(values, self.risk_free_annual_rate)
        monthly_vol = (metrics["annualized_volatility_pct"] / 100.0) / float(np.sqrt(12.0)) if metrics["annualized_volatility_pct"] > 0 else last_vol / float(np.sqrt(12.0))
        monthly_mu = (metrics["annualized_return_pct"] / 100.0) / 12.0
        var_95 = max(0.0, -(monthly_mu - 1.64485 * monthly_vol)) * 100.0
        var_99 = max(0.0, -(monthly_mu - 2.32635 * monthly_vol)) * 100.0

        avg_val = float(np.mean(values)) if values else float(client.initial_capital)
        turnover_pct = (
            (float(portfolio.cumulative_turnover_notional) / (2.0 * avg_val)) * 100.0
            if avg_val > 0
            else 0.0
        )

        return {
            "client_id": client_id,
            "initial_value": q_money(client.initial_capital),
            "current_value": snapshot.total_value,
            "total_return_pct": metrics["total_return_pct"],
            "annualized_return_pct": metrics["annualized_return_pct"],
            "annualized_volatility_pct": metrics["annualized_volatility_pct"],
            "sharpe_ratio": metrics["sharpe_ratio"],
            "max_drawdown_pct": metrics["max_drawdown_pct"],
            "var_95_monthly_pct": round(var_95, 4),
            "var_99_monthly_pct": round(var_99, 4),
            "total_transaction_costs": q_money(portfolio.total_transaction_costs),
            "portfolio_turnover_pct": round(turnover_pct, 2),
            "monthly_valuations": monthly_valuations,
        }

    @staticmethod
    def count_compliance_breaches(db: Session, simulation_id: Optional[str] = None) -> int:
        """Verify persisted transactions against compliance decisions; count any missing/mismatched/unapproved links."""
        q = db.query(TransactionORM, ComplianceDecisionORM).outerjoin(
            ComplianceDecisionORM,
            TransactionORM.compliance_decision_id == ComplianceDecisionORM.decision_id,
        )
        if simulation_id is not None:
            q = q.filter(TransactionORM.simulation_id == simulation_id)

        breaches = 0
        for tx, dec in q.all():
            if dec is None:
                breaches += 1
                continue
            expected_hash = hashlib.sha256(
                f"{tx.tx_id}|{tx.client_id}|{tx.action}|{tx.asset_class}|{q_qty(tx.quantity)}".encode("utf-8")
            ).hexdigest()
            if (
                dec.status != ComplianceStatus.APPROVED.value
                or dec.client_id != tx.client_id
                or dec.tx_id != tx.tx_id
                or dec.action != tx.action
                or dec.asset_class != tx.asset_class
                or q_qty(dec.quantity) != q_qty(tx.quantity)
                or dec.payload_hash != expected_hash
            ):
                breaches += 1
        return breaches

    def get_system_overview(
        self,
        db: Session,
        latest_market: MarketConditionSnapshot,
    ) -> Dict[str, Any]:
        clients = db.query(ClientORM).all()
        total_aum = ZERO
        initial_aum = ZERO
        for c in clients:
            initial_aum = q_money(initial_aum + q_money(c.initial_capital))
            snap = self.portfolio_engine.build_snapshot(db, c.client_id, latest_market.prices)
            total_aum = q_money(total_aum + snap.total_value)

        overall_ret = (
            round(((float(total_aum) / float(initial_aum)) - 1.0) * 100.0, 4)
            if initial_aum > ZERO
            else 0.0
        )

        executed_tx = db.query(TransactionORM).count()
        decisions_total = db.query(ComplianceDecisionORM).count()
        rejected_decisions = (
            db.query(ComplianceDecisionORM)
            .filter(ComplianceDecisionORM.status == ComplianceStatus.REJECTED.value)
            .count()
        )
        unapproved_executed = self.count_compliance_breaches(db)
        latest_sim = db.query(SimulationRunORM).order_by(SimulationRunORM.created_at.desc()).first()

        return {
            "total_aum": total_aum,
            "initial_aum": initial_aum,
            "managed_accounts": len(clients),
            "overall_return_pct": overall_ret,
            "total_transactions": max(executed_tx, decisions_total),
            "executed_transactions": executed_tx,
            "rejected_transactions": rejected_decisions,
            "compliance_violations_count": rejected_decisions,
            "compliance_breaches_executed": unapproved_executed,
            "current_market_regime": latest_market.regime.value,
            "current_month_index": latest_market.month_index,
            "stress_index": latest_market.stress_index,
            "latest_simulation_id": latest_sim.simulation_id if latest_sim else None,
        }
