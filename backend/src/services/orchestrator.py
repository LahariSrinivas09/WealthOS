"""Central Multi-Agent Orchestrator coordinating all 6 specialized agents with concurrency and failure isolation."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.src.agents.client_profiling import ClientProfilingAgent
from backend.src.agents.compliance import ComplianceAgent
from backend.src.agents.execution import ExecutionAgent
from backend.src.agents.market_intelligence import MarketIntelligenceAgent
from backend.src.agents.portfolio_strategy import PortfolioStrategyAgent
from backend.src.agents.risk_management import RiskManagementAgent
from backend.src.core.config import get_settings
from backend.src.core.decimal_utils import ZERO, q_money
from backend.src.core.exceptions import ComplianceRejectionError
from backend.src.core.logging import get_logger
from backend.src.database.orm import (
    AuditLogORM,
    CashYieldAccrualORM,
    ClientORM,
    PortfolioMonthlySnapshotORM,
    PortfolioORM,
    SimulationRunORM,
)
from backend.src.database.session import get_account_lock_manager, get_session_factory, sqlite_write_guard
from backend.src.models.domain import AssetClass, MarketConditionSnapshot, MarketRegime
from backend.src.services.analytics import AnalyticsService
from backend.src.services.portfolio_engine import PortfolioEngine
from simulation.market_simulator import MarketSimulator

logger = get_logger("wealthos.orchestrator")


class MultiAgentOrchestrator:
    """Coordinates Client Profiling, Market Intelligence, Strategy, Risk, Compliance, and Execution agents."""

    def __init__(self, transaction_cost_bps: int | None = None, max_workers: int | None = None) -> None:
        settings = get_settings()
        self.bps = transaction_cost_bps if transaction_cost_bps is not None else settings.transaction_cost_bps
        self.max_workers = max_workers if max_workers is not None else settings.max_workers

        self.client_agent = ClientProfilingAgent()
        self.market_agent = MarketIntelligenceAgent()
        self.strategy_agent = PortfolioStrategyAgent(transaction_cost_bps=self.bps)
        self.risk_agent = RiskManagementAgent()
        self.compliance_agent = ComplianceAgent(transaction_cost_bps=self.bps)
        self.execution_agent = ExecutionAgent(transaction_cost_bps=self.bps)
        self.portfolio_engine = PortfolioEngine(transaction_cost_bps=self.bps)
        self.analytics = AnalyticsService()
        self.lock_manager = get_account_lock_manager()

        self._market_lock = threading.Lock()
        # Default baseline market snapshot until a simulation runs
        self._current_market: MarketConditionSnapshot = MarketSimulator(seed=settings.default_simulation_seed, months=1).generate()[0]
        self._market_timeline: List[MarketConditionSnapshot] = [self._current_market]

    def get_current_market(self) -> MarketConditionSnapshot:
        with self._market_lock:
            return self._current_market

    def get_market_timeline(self) -> List[MarketConditionSnapshot]:
        with self._market_lock:
            return list(self._market_timeline)

    def set_market_timeline(self, timeline: List[MarketConditionSnapshot]) -> None:
        if not timeline:
            return
        with self._market_lock:
            self._market_timeline = list(timeline)
            self._current_market = timeline[-1]

    def get_agent_statuses(self) -> List[Dict[str, Any]]:
        return [
            self.client_agent.metrics.to_dict(),
            self.market_agent.metrics.to_dict(),
            self.strategy_agent.metrics.to_dict(),
            self.risk_agent.metrics.to_dict(),
            self.compliance_agent.metrics.to_dict(),
            self.execution_agent.metrics.to_dict(),
        ]

    def _process_single_client_month(
        self,
        client_id: str,
        simulation_id: str,
        market: MarketConditionSnapshot,
        rebalance_threshold: float,
        is_sqlite: bool,
    ) -> Dict[str, Any]:
        """Execute the 11-step per-account cycle in an isolated DB session and per-client lock."""
        session_factory = get_session_factory()
        db: Session = session_factory()
        proposed_count = 0
        executed_count = 0
        rejected_count = 0
        error_msg: Optional[str] = None

        try:
            with self.lock_manager.acquire(client_id):
                client = self.client_agent.get_client(db, client_id)
                portfolio = self.portfolio_engine.get_portfolio_orm(db, client_id)

                # Accrue risk-free yield idempotently inside SQLite write guard (never applied twice per month)
                if market.month_index >= 1:
                    cash_ret = market.monthly_returns.get(AssetClass.CASH, 0.0)
                    with sqlite_write_guard(db):
                        existing_accrual = (
                            db.query(CashYieldAccrualORM)
                            .filter(
                                CashYieldAccrualORM.simulation_id == simulation_id,
                                CashYieldAccrualORM.client_id == client_id,
                                CashYieldAccrualORM.month_index == market.month_index,
                            )
                            .first()
                        )
                        if existing_accrual is None:
                            interest = self.portfolio_engine.accrue_cash_yield(db, client_id, cash_ret)
                            db.add(
                                CashYieldAccrualORM(
                                    simulation_id=simulation_id,
                                    client_id=client_id,
                                    month_index=market.month_index,
                                    interest_amount=interest,
                                )
                            )
                            db.commit()

                # Step 2 & 5: Build portfolio valuation & evaluate pre-rebalance risk
                snapshot_before = self.portfolio_engine.build_snapshot(db, client_id, market.prices)
                risk_eval = self.risk_agent.evaluate_portfolio(
                    client=client,
                    snapshot=snapshot_before,
                    market=market,
                    peak_value=float(portfolio.peak_value),
                )

                # Step 4 & 6: Strategy generates target allocations and trade proposals
                eff_threshold = 0.015 if not risk_eval.within_limits else rebalance_threshold
                _targets, proposals = self.strategy_agent.generate_rebalance_trades(
                    client=client,
                    snapshot=snapshot_before,
                    market=market,
                    rebalance_threshold=eff_threshold,
                    simulation_id=simulation_id,
                    month_index=market.month_index,
                )

                # Step 7 & 8: Compliance validation + atomic execution per proposal
                for prop in proposals:
                    proposed_count += 1
                    try:
                        self.execution_agent.execute_trade(
                            db=db,
                            tx_id=prop.tx_id or f"TX-{uuid.uuid4().hex[:12]}",
                            client_id=client_id,
                            action=prop.action,
                            asset_class=prop.asset_class,
                            quantity=prop.quantity,
                            market=market,
                            rationale=prop.rationale,
                            simulation_id=simulation_id,
                            month_index=market.month_index,
                        )
                        executed_count += 1
                    except ComplianceRejectionError:
                        rejected_count += 1

                # Step 9 & 10: Refresh valuation, update peak_value, persist monthly snapshot
                snapshot_after = self.portfolio_engine.build_snapshot(db, client_id, market.prices)
                post_risk = self.risk_agent.evaluate_portfolio(
                    client=client,
                    snapshot=snapshot_after,
                    market=market,
                    peak_value=float(portfolio.peak_value),
                )

                new_peak = max(q_money(portfolio.peak_value), snapshot_after.total_value)
                prev_snap = (
                    db.query(PortfolioMonthlySnapshotORM)
                    .filter(
                        PortfolioMonthlySnapshotORM.simulation_id == simulation_id,
                        PortfolioMonthlySnapshotORM.client_id == client_id,
                        PortfolioMonthlySnapshotORM.month_index == market.month_index - 1,
                    )
                    .first()
                )
                prev_val = float(prev_snap.total_value) if prev_snap else float(client.initial_capital)
                cur_val = float(snapshot_after.total_value)
                init_val = float(client.initial_capital)
                m_ret = ((cur_val / prev_val) - 1.0) * 100.0 if prev_val > 0 else 0.0
                cum_ret = ((cur_val / init_val) - 1.0) * 100.0 if init_val > 0 else 0.0

                def _save_snapshot() -> None:
                    p_row = self.portfolio_engine.get_portfolio_orm(db, client_id)
                    p_row.peak_value = new_peak
                    db.add(
                        PortfolioMonthlySnapshotORM(
                            simulation_id=simulation_id,
                            client_id=client_id,
                            month_index=market.month_index,
                            total_value=snapshot_after.total_value,
                            cash_balance=snapshot_after.cash_balance,
                            monthly_return_pct=round(m_ret, 4),
                            cumulative_return_pct=round(cum_ret, 4),
                            drawdown_pct=round(post_risk.current_drawdown * 100.0, 4),
                            portfolio_volatility_pct=round(post_risk.portfolio_volatility * 100.0, 4),
                            allocations={k.value: float(v) for k, v in snapshot_after.allocations.items()},
                        )
                    )
                    db.commit()

                with sqlite_write_guard(db):
                    _save_snapshot()

                return {
                    "client_id": client_id,
                    "total_value": float(snapshot_after.total_value),
                    "proposed": proposed_count,
                    "executed": executed_count,
                    "rejected": rejected_count,
                    "error": None,
                }

        except Exception as exc:
            db.rollback()
            error_msg = str(exc)
            logger.error(
                "Account processing isolated failure",
                extra={"extra_fields": {"client_id": client_id, "month": market.month_index, "error": error_msg}},
            )
            return {
                "client_id": client_id,
                "total_value": None,
                "proposed": proposed_count,
                "executed": executed_count,
                "rejected": rejected_count,
                "error": error_msg,
            }
        finally:
            db.close()

    def reset_portfolios_to_initial(self, db: Session, client_ids: List[str]) -> None:
        """Reset existing simulation portfolios cleanly to initial capital for repeatable seeded runs."""
        from backend.src.database.orm import AssetHoldingORM

        with sqlite_write_guard(db):
            for cid in client_ids:
                client = self.client_agent.get_client(db, cid)
                portfolio = self.portfolio_engine.get_portfolio_orm(db, cid)
                portfolio.cash_balance = q_money(client.initial_capital)
                portfolio.realized_pnl = Decimal("0.00")
                portfolio.total_transaction_costs = Decimal("0.00")
                portfolio.cumulative_turnover_notional = Decimal("0.00")
                portfolio.peak_value = q_money(client.initial_capital)
                db.query(AssetHoldingORM).filter(AssetHoldingORM.portfolio_id == portfolio.portfolio_id).delete()
            db.commit()

    def run_simulation(
        self,
        db: Session,
        seed: int = 42,
        months: int = 24,
        client_count: int = 50,
        rebalance_threshold: float = 0.03,
        reset_portfolios: bool = True,
    ) -> SimulationRunORM:
        """Execute full multi-agent simulation across `client_count` accounts and `months` periods."""
        wall_start = time.perf_counter()
        simulation_id = f"SIM-{seed}-{uuid.uuid4().hex[:8].upper()}"
        is_sqlite = db.bind is not None and db.bind.dialect.name == "sqlite"

        # Step 1: Ensure deterministic client accounts exist
        clients = self.client_agent.seed_synthetic_clients(db, count=client_count)
        client_ids = [c.client_id for c in clients]
        initial_cap_map = {c.client_id: float(c.initial_capital) for c in clients}
        if reset_portfolios:
            self.reset_portfolios_to_initial(db, client_ids)

        initial_aum = sum((q_money(c.initial_capital) for c in clients), ZERO)

        # Step 3: Generate and persist deterministic market simulation
        timeline = self.market_agent.generate_and_load_market(db, simulation_id, seed=seed, months=months)
        self.set_market_timeline(timeline)

        total_proposed = 0
        total_executed = 0
        total_rejected = 0
        monthly_summary: List[Dict[str, Any]] = []
        failures: List[Dict[str, Any]] = []
        failed_clients: set[str] = set()

        # Process month 0 (initial deployment) through month `months`
        with ThreadPoolExecutor(max_workers=min(self.max_workers, max(1, len(client_ids)))) as executor:
            for market in timeline:
                self.market_agent.analyze_snapshot(market)
                self._current_market = market

                futures = {
                    executor.submit(
                        self._process_single_client_month,
                        cid,
                        simulation_id,
                        market,
                        rebalance_threshold,
                        is_sqlite,
                    ): cid
                    for cid in client_ids
                }

                month_aum = 0.0
                month_valid_initial_aum = 0.0
                month_proposed = 0
                month_executed = 0
                month_rejected = 0
                month_failed = 0

                for fut in as_completed(futures):
                    res = fut.result()
                    month_proposed += res["proposed"]
                    month_executed += res["executed"]
                    month_rejected += res["rejected"]
                    if res["error"] is not None or res["total_value"] is None:
                        month_failed += 1
                        failed_clients.add(res["client_id"])
                        failures.append(
                            {
                                "month_index": market.month_index,
                                "client_id": res["client_id"],
                                "error": res["error"] or "Unknown account processing failure",
                            }
                        )
                    else:
                        month_aum += res["total_value"]
                        month_valid_initial_aum += initial_cap_map[res["client_id"]]

                total_proposed += month_proposed
                total_executed += month_executed
                total_rejected += month_rejected

                agg_ret = (
                    ((month_aum / month_valid_initial_aum) - 1.0) * 100.0
                    if month_valid_initial_aum > 0
                    else 0.0
                )
                monthly_summary.append(
                    {
                        "month_index": market.month_index,
                        "regime": market.regime.value,
                        "stress_index": market.stress_index,
                        "aggregate_aum": round(month_aum, 2),
                        "aggregate_return_pct": round(agg_ret, 4),
                        "trades_proposed": month_proposed,
                        "trades_executed": month_executed,
                        "trades_rejected": month_rejected,
                        "failed_accounts": month_failed,
                        "prices": {k.value: float(v) for k, v in market.prices.items()},
                    }
                )

        # Step 11: Compute final per-client & aggregate quantitative metrics over valid accounts only
        final_market = timeline[-1]
        self.set_market_timeline(timeline)
        valid_client_ids = [cid for cid in client_ids if cid not in failed_clients]
        valid_initial_aum = sum(
            (q_money(c.initial_capital) for c in clients if c.client_id not in failed_clients), ZERO
        )
        final_aum = ZERO
        sharpes: List[float] = []
        drawdowns: List[float] = []
        total_tx_costs = ZERO
        client_results: List[Dict[str, Any]] = []

        for cid in valid_client_ids:
            perf = self.analytics.get_client_performance(
                db, cid, final_market.prices, latest_simulation_id=simulation_id
            )
            client = self.client_agent.get_client(db, cid)
            cur_val = q_money(perf["current_value"])
            final_aum = q_money(final_aum + cur_val)
            total_tx_costs = q_money(total_tx_costs + q_money(perf["total_transaction_costs"]))
            sharpes.append(perf["sharpe_ratio"])
            drawdowns.append(perf["max_drawdown_pct"])
            client_results.append(
                {
                    "client_id": cid,
                    "name": client.name,
                    "risk_tolerance": client.risk_tolerance,
                    "initial_value": float(perf["initial_value"]),
                    "final_value": float(cur_val),
                    "total_return_pct": perf["total_return_pct"],
                    "sharpe_ratio": perf["sharpe_ratio"],
                    "max_drawdown_pct": perf["max_drawdown_pct"],
                    "volatility_pct": perf["annualized_volatility_pct"],
                    "turnover_pct": perf["portfolio_turnover_pct"],
                }
            )

        agg_return_pct = (
            round(((float(final_aum) / float(valid_initial_aum)) - 1.0) * 100.0, 4)
            if valid_initial_aum > ZERO
            else 0.0
        )
        avg_sharpe = round(sum(sharpes) / len(sharpes), 4) if sharpes else 0.0
        worst_dd = round(max(drawdowns), 4) if drawdowns else 0.0
        elapsed = round(time.perf_counter() - wall_start, 4)

        if not failures:
            sim_status = "COMPLETED"
        elif valid_client_ids:
            sim_status = "PARTIAL"
        else:
            sim_status = "FAILED"

        actual_breaches = self.analytics.count_compliance_breaches(db, simulation_id=simulation_id)

        sim_row = SimulationRunORM(
            simulation_id=simulation_id,
            seed=seed,
            months=months,
            client_count=len(client_ids),
            status=sim_status,
            initial_aum=initial_aum,
            final_aum=final_aum,
            aggregate_return_pct=agg_return_pct,
            avg_sharpe_ratio=avg_sharpe,
            worst_max_drawdown_pct=worst_dd,
            total_trades_proposed=total_proposed,
            total_trades_executed=total_executed,
            total_trades_rejected=total_rejected,
            compliance_breaches_executed=actual_breaches,
            failed_operations_count=len(failures),
            failures=failures,
            total_transaction_costs=total_tx_costs,
            execution_time_seconds=elapsed,
            monthly_summary=monthly_summary,
            client_results=client_results,
        )
        with sqlite_write_guard(db):
            db.add(sim_row)
            db.add(
                AuditLogORM(
                    event_type="SIMULATION_COMPLETED" if sim_status == "COMPLETED" else f"SIMULATION_{sim_status}",
                    agent_name="MultiAgentOrchestrator",
                    outcome=sim_status,
                    details={
                        "simulation_id": simulation_id,
                        "seed": seed,
                        "months": months,
                        "client_count": len(client_ids),
                        "executed": total_executed,
                        "rejected": total_rejected,
                        "compliance_breaches_executed": actual_breaches,
                        "failed_operations_count": len(failures),
                        "elapsed_s": elapsed,
                    },
                )
            )
            db.commit()
        db.refresh(sim_row)
        return sim_row
