"""Market data and historical regime endpoints."""

from typing import List
from fastapi import APIRouter, Depends

from backend.src.api.deps import get_orchestrator, verify_api_key
from backend.src.models.domain import MarketConditionSnapshot
from backend.src.models.schemas import MarketPointResponse
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/market", tags=["Market"], dependencies=[Depends(verify_api_key)])


def _to_market_response(snap: MarketConditionSnapshot) -> MarketPointResponse:
    return MarketPointResponse(
        month_index=snap.month_index,
        timestamp=snap.timestamp,
        regime=snap.regime,
        stress_index=snap.stress_index,
        prices={k.value: v for k, v in snap.prices.items()},
        monthly_returns={k.value: round(v * 100.0, 4) for k, v in snap.monthly_returns.items()},
        annualized_volatility={k.value: round(v * 100.0, 4) for k, v in snap.annualized_volatility.items()},
        trend_signals={k.value: round(v * 100.0, 4) for k, v in snap.trend_signals.items()},
    )


@router.get("", response_model=MarketPointResponse)
def get_current_market(
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> MarketPointResponse:
    return _to_market_response(orch.get_current_market())


@router.get("/history", response_model=List[MarketPointResponse])
def get_market_history(
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> List[MarketPointResponse]:
    return [_to_market_response(m) for m in orch.get_market_timeline()]
