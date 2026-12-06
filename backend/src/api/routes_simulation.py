"""Simulation execution and retrieval endpoints."""

from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.core.exceptions import SimulationNotFoundError
from backend.src.database.orm import SimulationRunORM
from backend.src.models.schemas import SimulationRunRequest, SimulationSummaryResponse
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/simulation", tags=["Simulation"], dependencies=[Depends(verify_api_key)])


@router.post("/run", response_model=SimulationSummaryResponse)
def run_simulation(
    payload: SimulationRunRequest,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> SimulationSummaryResponse:
    sim = orch.run_simulation(
        db=db,
        seed=payload.seed,
        months=payload.months,
        client_count=payload.client_count,
        rebalance_threshold=payload.rebalance_threshold,
        reset_portfolios=True,
    )
    return SimulationSummaryResponse.model_validate(sim, from_attributes=True)


@router.get("", response_model=List[SimulationSummaryResponse])
def list_simulations(db: Session = Depends(get_db)) -> List[SimulationSummaryResponse]:
    rows = db.query(SimulationRunORM).order_by(SimulationRunORM.created_at.desc()).limit(20).all()
    return [SimulationSummaryResponse.model_validate(r, from_attributes=True) for r in rows]


@router.get("/{simulation_id}", response_model=SimulationSummaryResponse)
def get_simulation(simulation_id: str, db: Session = Depends(get_db)) -> SimulationSummaryResponse:
    sim = db.query(SimulationRunORM).filter(SimulationRunORM.simulation_id == simulation_id).first()
    if sim is None:
        raise SimulationNotFoundError(f"Simulation '{simulation_id}' not found")
    return SimulationSummaryResponse.model_validate(sim, from_attributes=True)
