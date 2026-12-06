"""Compliance validation, violations, decisions, and audit log endpoints."""

import uuid
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.database.orm import AuditLogORM, ComplianceDecisionORM
from backend.src.models.domain import ComplianceStatus
from backend.src.models.schemas import ComplianceDecisionResponse, ComplianceValidateRequest
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/compliance", tags=["Compliance"], dependencies=[Depends(verify_api_key)])


@router.post("/validate", response_model=ComplianceDecisionResponse)
def validate_compliance(
    payload: ComplianceValidateRequest,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> ComplianceDecisionResponse:
    tx_id = payload.tx_id or f"VAL-{uuid.uuid4().hex[:12].upper()}"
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
    return ComplianceDecisionResponse(
        decision_id=decision.decision_id,
        tx_id=decision.tx_id,
        client_id=decision.client_id,
        status=decision.status,
        violation_category=decision.violation_category,
        severity=decision.severity,
        explanation=decision.explanation,
        rules_checked=decision.rules_checked,
        decided_at=decision.decided_at,
    )


@router.get("/violations", response_model=List[ComplianceDecisionResponse])
def list_violations(
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
) -> List[ComplianceDecisionResponse]:
    rows = (
        db.query(ComplianceDecisionORM)
        .filter(ComplianceDecisionORM.status == ComplianceStatus.REJECTED.value)
        .order_by(ComplianceDecisionORM.decided_at.desc())
        .limit(limit)
        .all()
    )
    return [ComplianceDecisionResponse.model_validate(r, from_attributes=True) for r in rows]


@router.get("/decisions", response_model=List[ComplianceDecisionResponse])
def list_all_decisions(
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
) -> List[ComplianceDecisionResponse]:
    rows = (
        db.query(ComplianceDecisionORM)
        .order_by(ComplianceDecisionORM.decided_at.desc())
        .limit(limit)
        .all()
    )
    return [ComplianceDecisionResponse.model_validate(r, from_attributes=True) for r in rows]


@router.get("/audit", response_model=List[Dict[str, Any]])
def list_audit_logs(
    limit: int = Query(default=150, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    rows = db.query(AuditLogORM).order_by(AuditLogORM.id.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "agent_name": r.agent_name,
            "client_id": r.client_id,
            "tx_id": r.tx_id,
            "outcome": r.outcome,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
