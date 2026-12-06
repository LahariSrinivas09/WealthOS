"""Trading proposal, execution, and transaction history endpoints."""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.core.decimal_utils import q_money, q_price, q_qty
from backend.src.database.orm import TransactionORM
from backend.src.models.domain import AssetClass, TradeAction
from backend.src.models.schemas import (
    ComplianceDecisionResponse,
    TradeExecuteRequest,
    TradeProposalResponse,
    TradeProposeRequest,
    TradeRecordResponse,
)
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/trades", tags=["Trades"], dependencies=[Depends(verify_api_key)])


@router.post("/propose", response_model=TradeProposalResponse)
def propose_trade(
    payload: TradeProposeRequest,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> TradeProposalResponse:
    tx_id = payload.tx_id or f"TRD-{uuid.uuid4().hex[:12].upper()}"
    market = orch.get_current_market()
    decision = orch.compliance_agent.validate_trade(
        db=db,
        tx_id=tx_id,
        client_id=payload.client_id,
        action=payload.action,
        asset_class=payload.asset_class,
        quantity=payload.quantity,
        market=market,
        persist=True,
    )
    db.commit()

    unit_price = q_price(market.prices[payload.asset_class])
    notional = q_money(q_qty(payload.quantity) * unit_price)
    cost = orch.portfolio_engine.calculate_transaction_cost(notional)

    return TradeProposalResponse(
        tx_id=tx_id,
        client_id=payload.client_id,
        action=payload.action,
        asset_class=payload.asset_class,
        quantity=q_qty(payload.quantity),
        estimated_price=unit_price,
        estimated_notional=notional,
        estimated_cost=cost,
        compliance_decision=ComplianceDecisionResponse(
            decision_id=decision.decision_id,
            tx_id=decision.tx_id,
            client_id=decision.client_id,
            status=decision.status,
            violation_category=decision.violation_category,
            severity=decision.severity,
            explanation=decision.explanation,
            rules_checked=decision.rules_checked,
            decided_at=decision.decided_at,
        ),
    )


@router.post("/execute", response_model=TradeRecordResponse)
def execute_trade(
    payload: TradeExecuteRequest,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> TradeRecordResponse:
    market = orch.get_current_market()
    tx_row = orch.execution_agent.execute_trade(
        db=db,
        tx_id=payload.tx_id,
        client_id=payload.client_id,
        action=payload.action,
        asset_class=payload.asset_class,
        quantity=payload.quantity,
        market=market,
        rationale=payload.rationale,
    )
    return TradeRecordResponse(
        tx_id=tx_row.tx_id,
        client_id=tx_row.client_id,
        action=TradeAction(tx_row.action),
        asset_class=AssetClass(tx_row.asset_class),
        quantity=tx_row.quantity,
        execution_price=tx_row.execution_price,
        notional_amount=tx_row.notional_amount,
        transaction_cost=tx_row.transaction_cost,
        status=tx_row.status,
        compliance_decision_id=tx_row.compliance_decision_id,
        rationale=tx_row.rationale,
        executed_at=tx_row.executed_at,
    )


@router.get("", response_model=List[TradeRecordResponse])
def list_trades(
    client_id: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
) -> List[TradeRecordResponse]:
    q = db.query(TransactionORM)
    if client_id:
        q = q.filter(TransactionORM.client_id == client_id)
    rows = q.order_by(TransactionORM.executed_at.desc()).limit(limit).all()
    return [
        TradeRecordResponse(
            tx_id=r.tx_id,
            client_id=r.client_id,
            action=TradeAction(r.action),
            asset_class=AssetClass(r.asset_class),
            quantity=r.quantity,
            execution_price=r.execution_price,
            notional_amount=r.notional_amount,
            transaction_cost=r.transaction_cost,
            status=r.status,
            compliance_decision_id=r.compliance_decision_id,
            rationale=r.rationale,
            executed_at=r.executed_at,
        )
        for r in rows
    ]
