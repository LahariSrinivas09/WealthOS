"""Agent 6: Execution Agent - atomic, idempotent, compliance-gated trade execution."""

import time
from decimal import Decimal
from typing import Optional
from sqlalchemy.orm import Session

from backend.src.agents.base import BaseAgent
from backend.src.agents.compliance import ComplianceAgent
from backend.src.core.config import get_settings
from backend.src.core.decimal_utils import q_price, q_qty
from backend.src.core.exceptions import (
    AccountIsolationError,
    ComplianceBypassAttemptError,
    ComplianceRejectionError,
    DuplicateTransactionError,
)
from backend.src.database.orm import AuditLogORM, ComplianceDecisionORM, PortfolioORM, TransactionORM
from backend.src.database.session import get_account_lock_manager, sqlite_write_guard
from backend.src.models.domain import AssetClass, ComplianceStatus, MarketConditionSnapshot, TradeAction
from backend.src.services.portfolio_engine import PortfolioEngine


class ExecutionAgent(BaseAgent):
    """Executes only compliance-approved transactions atomically with idempotency and rollback guarantees."""

    def __init__(self, transaction_cost_bps: int | None = None) -> None:
        super().__init__(
            name="ExecutionAgent",
            responsibility="Enforce compliance gate, execute atomic BUY/SELL updates, and guarantee idempotency.",
        )
        self.bps = transaction_cost_bps if transaction_cost_bps is not None else get_settings().transaction_cost_bps
        self.portfolio_engine = PortfolioEngine(transaction_cost_bps=self.bps)
        self.compliance_agent = ComplianceAgent(transaction_cost_bps=self.bps)
        self.lock_manager = get_account_lock_manager()

    def execute_trade(
        self,
        db: Session,
        tx_id: str,
        client_id: str,
        action: TradeAction,
        asset_class: AssetClass,
        quantity: Decimal,
        market: MarketConditionSnapshot,
        rationale: Optional[str] = None,
        simulation_id: Optional[str] = None,
        month_index: Optional[int] = None,
        expected_decision_id: Optional[str] = None,
        inject_failure_after_debit: bool = False,
    ) -> TransactionORM:
        """Atomically validate compliance and execute a trade under per-client account lock."""
        start = time.perf_counter()
        qty = q_qty(quantity)

        with self.lock_manager.acquire(client_id):
            with sqlite_write_guard(db):
                try:
                    payload_hash = self.compliance_agent.compute_payload_hash(
                        tx_id, client_id, action, asset_class, qty
                    )

                    # 1-4. Check existing executed transaction first for exact idempotent retry
                    existing_tx = db.query(TransactionORM).filter(TransactionORM.tx_id == tx_id).first()
                    if existing_tx is not None:
                        if existing_tx.client_id != client_id:
                            raise AccountIsolationError(
                                f"Transaction '{tx_id}' belongs to client '{existing_tx.client_id}', not '{client_id}'"
                            )
                        if (
                            existing_tx.action != action.value
                            or existing_tx.asset_class != asset_class.value
                            or q_qty(existing_tx.quantity) != qty
                        ):
                            raise DuplicateTransactionError(
                                f"Transaction ID '{tx_id}' already executed with different parameters"
                            )
                        # On an exact retry, if expected_decision_id is provided, ensure it belongs to this exact tx/client
                        if expected_decision_id is not None:
                            prior_dec = (
                                db.query(ComplianceDecisionORM)
                                .filter(ComplianceDecisionORM.decision_id == expected_decision_id)
                                .first()
                            )
                            if prior_dec is None:
                                raise ComplianceBypassAttemptError(
                                    "Provided compliance_decision_id does not exist"
                                )
                            if prior_dec.client_id != client_id:
                                raise AccountIsolationError(
                                    f"Compliance decision '{expected_decision_id}' belongs to another client"
                                )
                            if prior_dec.tx_id != tx_id or prior_dec.payload_hash != payload_hash:
                                raise ComplianceBypassAttemptError(
                                    "Provided compliance_decision_id does not match retried transaction"
                                )
                        self._timed_record(
                            start,
                            success=True,
                            summary={"tx_id": tx_id, "client_id": client_id, "status": "IDEMPOTENT_REPLAY"},
                        )
                        return existing_tx

                    # 5-7. For a genuinely new transaction, validate expected_decision_id & reject consumed approvals
                    if expected_decision_id is not None:
                        prior_dec = (
                            db.query(ComplianceDecisionORM)
                            .filter(ComplianceDecisionORM.decision_id == expected_decision_id)
                            .first()
                        )
                        if prior_dec is None:
                            raise ComplianceBypassAttemptError(
                                "Provided compliance_decision_id is invalid"
                            )
                        if prior_dec.client_id != client_id:
                            raise AccountIsolationError(
                                f"Compliance decision '{expected_decision_id}' belongs to another client"
                            )
                        if prior_dec.consumed:
                            raise ComplianceBypassAttemptError(
                                f"Compliance decision '{expected_decision_id}' has already been consumed"
                            )
                        if prior_dec.payload_hash != payload_hash:
                            raise ComplianceBypassAttemptError(
                                "Provided compliance_decision_id does not match trade payload"
                            )
                        if prior_dec.status != ComplianceStatus.APPROVED.value:
                            raise ComplianceRejectionError(prior_dec.explanation)

                    # Check if tx_id already has a compliance decision (cross-client, changed payload, or rejected)
                    prior_tx_dec = (
                        db.query(ComplianceDecisionORM)
                        .filter(
                            ComplianceDecisionORM.tx_id == tx_id,
                            (
                                ComplianceDecisionORM.violation_category.is_(None)
                                | (ComplianceDecisionORM.violation_category != "ACCOUNT_ISOLATION_BREACH")
                            ),
                        )
                        .order_by(ComplianceDecisionORM.decided_at.desc())
                        .first()
                    )
                    if prior_tx_dec is not None:
                        if prior_tx_dec.client_id != client_id:
                            raise AccountIsolationError(
                                f"Compliance decision for '{tx_id}' belongs to another client"
                            )
                        if prior_tx_dec.payload_hash != payload_hash:
                            raise DuplicateTransactionError(
                                f"Transaction ID '{tx_id}' already has a compliance decision with different parameters"
                            )
                        if prior_tx_dec.status == ComplianceStatus.REJECTED.value:
                            raise ComplianceRejectionError(
                                prior_tx_dec.explanation,
                                details={
                                    "decision_id": prior_tx_dec.decision_id,
                                    "violation_category": prior_tx_dec.violation_category,
                                },
                            )

                    # 8. Mandatory fresh compliance validation immediately before execution
                    decision = self.compliance_agent.validate_trade(
                        db=db,
                        tx_id=tx_id,
                        client_id=client_id,
                        action=action,
                        asset_class=asset_class,
                        quantity=qty,
                        market=market,
                        persist=True,
                    )
                    if decision.status != ComplianceStatus.APPROVED:
                        db.commit()
                        raise ComplianceRejectionError(
                            decision.explanation,
                            details={
                                "decision_id": decision.decision_id,
                                "violation_category": decision.violation_category,
                                "severity": decision.severity.value,
                            },
                        )

                    # 9. Atomic portfolio update inside savepoint so any failure rolls back accounting cleanly
                    unit_price = q_price(market.prices[asset_class])
                    with db.begin_nested():
                        portfolio: PortfolioORM = self.portfolio_engine.get_portfolio_orm(db, client_id)
                        if action == TradeAction.BUY:
                            notional, tx_cost = self.portfolio_engine.apply_buy(
                                db, client_id, asset_class, qty, unit_price
                            )
                        else:
                            notional, tx_cost = self.portfolio_engine.apply_sell(
                                db, client_id, asset_class, qty, unit_price
                            )

                        if inject_failure_after_debit:
                            raise RuntimeError("Simulated execution failure after portfolio mutation")

                        dec_row = (
                            db.query(ComplianceDecisionORM)
                            .filter(ComplianceDecisionORM.decision_id == decision.decision_id)
                            .first()
                        )
                        if dec_row is not None:
                            dec_row.consumed = True

                        if expected_decision_id is not None:
                            exp_row = (
                                db.query(ComplianceDecisionORM)
                                .filter(ComplianceDecisionORM.decision_id == expected_decision_id)
                                .first()
                            )
                            if exp_row is not None:
                                exp_row.consumed = True

                        tx_row = TransactionORM(
                            tx_id=tx_id,
                            client_id=client_id,
                            portfolio_id=portfolio.portfolio_id,
                            compliance_decision_id=decision.decision_id,
                            compliance_status=ComplianceStatus.APPROVED.value,
                            action=action.value,
                            asset_class=asset_class.value,
                            quantity=qty,
                            execution_price=unit_price,
                            notional_amount=notional,
                            transaction_cost=tx_cost,
                            status="EXECUTED",
                            rationale=rationale,
                            simulation_id=simulation_id,
                            month_index=month_index,
                        )
                        db.add(tx_row)
                        db.add(
                            AuditLogORM(
                                event_type="TRADE_EXECUTED",
                                agent_name=self.metrics.name,
                                client_id=client_id,
                                tx_id=tx_id,
                                outcome="EXECUTED",
                                details={
                                    "action": action.value,
                                    "asset_class": asset_class.value,
                                    "quantity": str(qty),
                                    "price": str(unit_price),
                                    "notional": str(notional),
                                    "transaction_cost": str(tx_cost),
                                    "compliance_decision_id": decision.decision_id,
                                },
                            )
                        )
                        db.flush()

                    db.commit()
                    db.refresh(tx_row)
                    self._timed_record(
                        start,
                        success=True,
                        summary={"tx_id": tx_id, "client_id": client_id, "action": action.value, "status": "EXECUTED"},
                    )
                    return tx_row

                except ComplianceRejectionError:
                    self._timed_record(start, success=True, summary={"tx_id": tx_id, "status": "REJECTED_BY_COMPLIANCE"})
                    raise
                except Exception as exc:
                    db.rollback()
                    self._timed_record(start, success=False, summary={"tx_id": tx_id, "error": str(exc)})
                    raise
