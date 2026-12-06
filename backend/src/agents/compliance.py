"""Agent 5: Deterministic Compliance Agent - independent pre-trade gatekeeper enforcing 7 mandatory rules."""

import hashlib
import time
import uuid
from decimal import Decimal
from typing import Dict, List, Optional
from sqlalchemy.orm import Session

from backend.src.agents.base import BaseAgent
from backend.src.agents.risk_management import RiskManagementAgent
from backend.src.core.config import get_settings
from backend.src.core.decimal_utils import BPS_DIVISOR, ZERO, q_money, q_pct, q_price, q_qty
from backend.src.database.orm import AuditLogORM, ClientORM, ComplianceDecisionORM, TransactionORM
from backend.src.models.domain import (
    AssetClass,
    ComplianceResult,
    ComplianceStatus,
    MarketConditionSnapshot,
    PortfolioSnapshot,
    TRADEABLE_ASSETS,
    TradeAction,
    ViolationSeverity,
)
from backend.src.services.portfolio_engine import PortfolioEngine


class ComplianceAgent(BaseAgent):
    """Independent deterministic compliance engine. No strategy or LLM output can bypass these checks."""

    def __init__(self, transaction_cost_bps: int | None = None) -> None:
        super().__init__(
            name="ComplianceAgent",
            responsibility="Enforce pre-trade restrictions, cash/holdings sufficiency, allocation limits, and risk ceilings.",
        )
        self.bps = transaction_cost_bps if transaction_cost_bps is not None else get_settings().transaction_cost_bps
        self.portfolio_engine = PortfolioEngine(transaction_cost_bps=self.bps)
        self.risk_agent = RiskManagementAgent()

    @staticmethod
    def compute_payload_hash(
        tx_id: str,
        client_id: str,
        action: TradeAction,
        asset_class: AssetClass,
        quantity: Decimal,
    ) -> str:
        raw = f"{tx_id}|{client_id}|{action.value}|{asset_class.value}|{q_qty(quantity)}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _record_decision(
        self,
        db: Session,
        tx_id: str,
        client_id: str,
        action: TradeAction,
        asset_class: AssetClass,
        quantity: Decimal,
        status: ComplianceStatus,
        violation_category: Optional[str],
        severity: ViolationSeverity,
        explanation: str,
        rules_checked: List[str],
        payload_hash: str,
        persist: bool = True,
    ) -> ComplianceResult:
        decision_id = f"CMP-{uuid.uuid4().hex[:12].upper()}"
        result = ComplianceResult(
            decision_id=decision_id,
            tx_id=tx_id,
            client_id=client_id,
            status=status,
            violation_category=violation_category,
            severity=severity,
            explanation=explanation,
            rules_checked=rules_checked,
            payload_hash=payload_hash,
        )
        if persist:
            db.add(
                ComplianceDecisionORM(
                    decision_id=decision_id,
                    tx_id=tx_id,
                    client_id=client_id,
                    action=action.value,
                    asset_class=asset_class.value,
                    quantity=q_qty(quantity),
                    status=status.value,
                    violation_category=violation_category,
                    severity=severity.value,
                    explanation=explanation,
                    rules_checked=rules_checked,
                    payload_hash=payload_hash,
                    consumed=False,
                    decided_at=result.decided_at,
                )
            )
            db.add(
                AuditLogORM(
                    event_type="COMPLIANCE_VALIDATION",
                    agent_name=self.metrics.name,
                    client_id=client_id,
                    tx_id=tx_id,
                    outcome=status.value,
                    details={
                        "decision_id": decision_id,
                        "action": action.value,
                        "asset_class": asset_class.value,
                        "quantity": str(q_qty(quantity)),
                        "violation_category": violation_category,
                        "severity": severity.value,
                        "explanation": explanation,
                    },
                )
            )
            db.flush()
        return result

    def validate_trade(
        self,
        db: Session,
        tx_id: str,
        client_id: str,
        action: TradeAction,
        asset_class: AssetClass,
        quantity: Decimal,
        market: MarketConditionSnapshot,
        persist: bool = True,
    ) -> ComplianceResult:
        """Deterministically validate a proposed transaction immediately prior to execution."""
        start = time.perf_counter()
        rules_checked: List[str] = []
        qty = q_qty(quantity)
        payload_hash = self.compute_payload_hash(tx_id, client_id, action, asset_class, qty)

        def reject(category: str, severity: ViolationSeverity, explanation: str) -> ComplianceResult:
            res = self._record_decision(
                db=db,
                tx_id=tx_id,
                client_id=client_id,
                action=action,
                asset_class=asset_class,
                quantity=qty,
                status=ComplianceStatus.REJECTED,
                violation_category=category,
                severity=severity,
                explanation=explanation,
                rules_checked=rules_checked,
                payload_hash=payload_hash,
                persist=persist,
            )
            self._timed_record(
                start,
                success=True,
                summary={"tx_id": tx_id, "client_id": client_id, "status": "REJECTED", "category": category},
            )
            return res

        # Rule 1: Client existence and account association
        rules_checked.append("CLIENT_PROFILE_ISOLATION")
        client: Optional[ClientORM] = db.query(ClientORM).filter(ClientORM.client_id == client_id).first()
        if client is None:
            # Cannot attach FK ComplianceDecisionORM when client doesn't exist; record audit log safely
            res = self._record_decision(
                db=db,
                tx_id=tx_id,
                client_id=client_id,
                action=action,
                asset_class=asset_class,
                quantity=qty,
                status=ComplianceStatus.REJECTED,
                violation_category="INVALID_CLIENT",
                severity=ViolationSeverity.CRITICAL,
                explanation=f"Client '{client_id}' does not exist.",
                rules_checked=rules_checked,
                payload_hash=payload_hash,
                persist=False,
            )
            db.add(
                AuditLogORM(
                    event_type="COMPLIANCE_VALIDATION",
                    agent_name=self.metrics.name,
                    client_id=client_id,
                    tx_id=tx_id,
                    outcome="REJECTED",
                    details={"violation_category": "INVALID_CLIENT", "explanation": res.explanation},
                )
            )
            db.flush()
            self._timed_record(start, success=True, summary={"tx_id": tx_id, "status": "REJECTED", "category": "INVALID_CLIENT"})
            return res

        # Rule 2: Tradeable asset, positive quantity, valid market price
        rules_checked.append("ASSET_AND_QUANTITY_VALIDITY")
        if asset_class not in TRADEABLE_ASSETS:
            return reject(
                "NON_TRADEABLE_ASSET",
                ViolationSeverity.HIGH,
                f"Asset class '{asset_class.value}' is not directly tradeable.",
            )
        if qty <= ZERO:
            return reject(
                "INVALID_QUANTITY",
                ViolationSeverity.HIGH,
                f"Transaction quantity must be strictly positive; got {qty}.",
            )
        raw_price = market.prices.get(asset_class)
        if raw_price is None or q_price(raw_price) <= ZERO:
            return reject(
                "MISSING_MARKET_PRICE",
                ViolationSeverity.CRITICAL,
                f"Valid market price unavailable for {asset_class.value}.",
            )
        unit_price = q_price(raw_price)

        # Rule 3: Client-specific asset restrictions (BUY of restricted asset is strictly prohibited)
        rules_checked.append("INVESTMENT_RESTRICTIONS")
        restricted = {r.upper() for r in (client.restricted_assets or [])}
        if action == TradeAction.BUY and asset_class.value in restricted:
            return reject(
                "RESTRICTED_ASSET_VIOLATION",
                ViolationSeverity.CRITICAL,
                f"Client '{client_id}' policy strictly prohibits buying restricted asset '{asset_class.value}'.",
            )

        # Rule 4: Cross-client tx_id collision and same-client payload conflict checks across transactions & decisions
        rules_checked.append("TRANSACTION_OWNERSHIP_ISOLATION")
        existing_tx = db.query(TransactionORM).filter(TransactionORM.tx_id == tx_id).first()
        if existing_tx is not None:
            if existing_tx.client_id != client_id:
                return reject(
                    "ACCOUNT_ISOLATION_BREACH",
                    ViolationSeverity.CRITICAL,
                    f"Transaction ID '{tx_id}' belongs to another client account.",
                )
            existing_tx_hash = self.compute_payload_hash(
                tx_id,
                existing_tx.client_id,
                TradeAction(existing_tx.action),
                AssetClass(existing_tx.asset_class),
                q_qty(existing_tx.quantity),
            )
            if existing_tx_hash != payload_hash:
                return reject(
                    "TX_ID_PAYLOAD_CONFLICT",
                    ViolationSeverity.HIGH,
                    f"Transaction ID '{tx_id}' already exists for client '{client_id}' with a different payload.",
                )

        existing_dec_other = (
            db.query(ComplianceDecisionORM)
            .filter(
                ComplianceDecisionORM.tx_id == tx_id,
                ComplianceDecisionORM.client_id != client_id,
                (
                    ComplianceDecisionORM.violation_category.is_(None)
                    | (ComplianceDecisionORM.violation_category != "ACCOUNT_ISOLATION_BREACH")
                ),
            )
            .first()
        )
        if existing_dec_other is not None:
            return reject(
                "ACCOUNT_ISOLATION_BREACH",
                ViolationSeverity.CRITICAL,
                f"Transaction ID '{tx_id}' already has a compliance decision for another client account.",
            )

        existing_dec_same_diff_payload = (
            db.query(ComplianceDecisionORM)
            .filter(
                ComplianceDecisionORM.tx_id == tx_id,
                ComplianceDecisionORM.client_id == client_id,
                ComplianceDecisionORM.payload_hash != payload_hash,
            )
            .first()
        )
        if existing_dec_same_diff_payload is not None:
            return reject(
                "TX_ID_PAYLOAD_CONFLICT",
                ViolationSeverity.HIGH,
                f"Transaction ID '{tx_id}' already has a compliance decision with a different trade payload.",
            )

        # Build fresh portfolio snapshot from DB
        snapshot: PortfolioSnapshot = self.portfolio_engine.build_snapshot(db, client_id, market.prices)
        notional = q_money(qty * unit_price)
        tx_cost = q_money((notional * Decimal(self.bps)) / BPS_DIVISOR)

        # Rule 5: Cash conservation (BUY) / Holdings conservation (SELL)
        rules_checked.append("CASH_AND_HOLDINGS_SUFFICIENCY")
        if action == TradeAction.BUY:
            total_debit = q_money(notional + tx_cost)
            if snapshot.cash_balance < total_debit:
                return reject(
                    "INSUFFICIENT_CASH",
                    ViolationSeverity.HIGH,
                    f"BUY requires {total_debit} (notional {notional} + fee {tx_cost}), but available cash is {snapshot.cash_balance}.",
                )
            post_cash = q_money(snapshot.cash_balance - total_debit)
        else:
            owned_qty = snapshot.holdings[asset_class].quantity
            if owned_qty < qty:
                return reject(
                    "INSUFFICIENT_HOLDINGS",
                    ViolationSeverity.HIGH,
                    f"SELL requests {qty} units of {asset_class.value}, but portfolio holds {owned_qty}.",
                )
            net_proceeds = q_money(notional - tx_cost)
            post_cash = q_money(snapshot.cash_balance + net_proceeds)

        # Simulate post-trade asset market values and weights
        post_mv: Dict[AssetClass, Decimal] = {}
        for a in TRADEABLE_ASSETS:
            cur_mv = snapshot.holdings[a].market_value
            if a == asset_class:
                if action == TradeAction.BUY:
                    post_mv[a] = q_money(cur_mv + notional)
                else:
                    rem_qty = q_qty(snapshot.holdings[a].quantity - qty)
                    post_mv[a] = q_money(rem_qty * unit_price)
            else:
                post_mv[a] = cur_mv

        post_total = q_money(post_cash + sum(post_mv.values(), ZERO))
        if post_total <= ZERO:
            return reject(
                "INVALID_POST_TRADE_EQUITY",
                ViolationSeverity.CRITICAL,
                "Post-trade portfolio total value would be non-positive.",
            )

        post_weights: Dict[AssetClass, Decimal] = {
            a: q_pct(post_mv[a] / post_total) for a in TRADEABLE_ASSETS
        }
        post_weights[AssetClass.CASH] = q_pct(post_cash / post_total)

        # Rule 6: Hard asset allocation limits & liquidity requirement (enforced on both BUY and SELL)
        rules_checked.append("ALLOCATION_AND_LIQUIDITY_LIMITS")
        max_limits = {
            AssetClass.EQUITY: q_pct(client.max_equity_pct),
            AssetClass.FIXED_INCOME: q_pct(client.max_fixed_income_pct),
            AssetClass.ALTERNATIVE: q_pct(client.max_alternative_pct),
            AssetClass.CASH: q_pct(client.max_cash_pct),
        }
        pre_weights = snapshot.allocations

        # Documented 1-bp (0.0001) quantization tolerance matching PCT_QUANT (Decimal("0.0001"))
        allocation_tolerance = Decimal("0.0001")
        for a in AssetClass:
            if post_weights[a] > max_limits[a]:
                newly_breached = pre_weights[a] <= max_limits[a]
                direct_overweight_buy = action == TradeAction.BUY and a == asset_class
                worsened_violation = (post_weights[a] - pre_weights[a]) > allocation_tolerance
                if newly_breached or direct_overweight_buy or worsened_violation:
                    return reject(
                        "ALLOCATION_LIMIT_EXCEEDED",
                        ViolationSeverity.HIGH,
                        f"Post-trade {a.value} allocation {float(post_weights[a]):.2%} exceeds client limit {float(max_limits[a]):.2%}.",
                    )

        liquidity_floor = q_pct(client.liquidity_requirement_pct)
        if post_weights[AssetClass.CASH] < liquidity_floor:
            if action == TradeAction.BUY or post_weights[AssetClass.CASH] < pre_weights[AssetClass.CASH]:
                return reject(
                    "LIQUIDITY_FLOOR_BREACH",
                    ViolationSeverity.HIGH,
                    f"Post-trade cash {float(post_weights[AssetClass.CASH]):.2%} falls below client liquidity requirement {float(liquidity_floor):.2%}.",
                )

        # Rule 7: Portfolio volatility risk ceiling
        rules_checked.append("RISK_CEILING_VALIDATION")
        pre_weights_f = {a: float(snapshot.allocations[a]) for a in AssetClass}
        post_weights_f = {a: float(post_weights[a]) for a in AssetClass}
        pre_vol = self.risk_agent.compute_portfolio_volatility(pre_weights_f, market)
        post_vol = self.risk_agent.compute_portfolio_volatility(post_weights_f, market)
        vol_ceiling = float(client.max_volatility_ceiling)

        # Reject trades that push volatility above ceiling (or worsen an already elevated volatility)
        if post_vol > vol_ceiling + 1e-4 and post_vol > pre_vol + 1e-5:
            return reject(
                "RISK_CEILING_BREACH",
                ViolationSeverity.HIGH,
                f"Post-trade annualized volatility {post_vol:.2%} exceeds client ceiling {vol_ceiling:.2%}.",
            )

        # All mandatory compliance checks passed
        res = self._record_decision(
            db=db,
            tx_id=tx_id,
            client_id=client_id,
            action=action,
            asset_class=asset_class,
            quantity=qty,
            status=ComplianceStatus.APPROVED,
            violation_category=None,
            severity=ViolationSeverity.NONE,
            explanation=f"Approved {action.value} {qty} {asset_class.value} @ {unit_price}; post-trade vol {post_vol:.2%}.",
            rules_checked=rules_checked,
            payload_hash=payload_hash,
            persist=persist,
        )
        self._timed_record(
            start,
            success=True,
            summary={"tx_id": tx_id, "client_id": client_id, "status": "APPROVED"},
        )
        return res
