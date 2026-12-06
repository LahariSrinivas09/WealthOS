"""Portfolio management and performance endpoints."""

from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.core.decimal_utils import ZERO
from backend.src.core.exceptions import PortfolioNotFoundError
from backend.src.models.domain import AssetClass, RiskTolerance, InvestmentObjective, TRADEABLE_ASSETS
from backend.src.models.schemas import HoldingResponse, PortfolioPerformanceResponse, PortfolioResponse
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api/portfolios", tags=["Portfolios"], dependencies=[Depends(verify_api_key)])


def _to_portfolio_response(db: Session, orch: MultiAgentOrchestrator, client_id: str) -> PortfolioResponse:
    client = orch.client_agent.get_client(db, client_id)
    portfolio = orch.portfolio_engine.get_portfolio_orm(db, client_id)
    market = orch.get_current_market()
    snap = orch.portfolio_engine.build_snapshot(db, client_id, market.prices)

    invested = sum((snap.holdings[a].market_value for a in TRADEABLE_ASSETS), ZERO)
    init_cap = float(client.initial_capital)
    cum_ret = ((float(snap.total_value) / init_cap) - 1.0) * 100.0 if init_cap > 0 else 0.0

    holdings_list = [
        HoldingResponse(
            asset_class=a,
            ticker=snap.holdings[a].ticker,
            quantity=snap.holdings[a].quantity,
            average_cost=snap.holdings[a].average_cost,
            current_price=snap.holdings[a].current_price,
            market_value=snap.holdings[a].market_value,
            unrealized_pnl=snap.holdings[a].unrealized_pnl,
            weight=snap.allocations[a],
        )
        for a in TRADEABLE_ASSETS
    ]

    return PortfolioResponse(
        client_id=client.client_id,
        client_name=client.name,
        risk_tolerance=RiskTolerance(client.risk_tolerance),
        investment_objective=InvestmentObjective(client.investment_objective),
        cash_balance=snap.cash_balance,
        invested_value=invested,
        total_value=snap.total_value,
        realized_pnl=snap.realized_pnl,
        unrealized_pnl=snap.unrealized_pnl,
        cumulative_return_pct=round(cum_ret, 4),
        allocations={k.value: v for k, v in snap.allocations.items()},
        holdings=holdings_list,
        updated_at=portfolio.updated_at,
    )


@router.get("", response_model=List[PortfolioResponse])
def list_portfolios(
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> List[PortfolioResponse]:
    clients = orch.client_agent.list_clients(db)
    return [_to_portfolio_response(db, orch, c.client_id) for c in clients]


@router.get("/{client_id}", response_model=PortfolioResponse)
def get_portfolio(
    client_id: str,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> PortfolioResponse:
    return _to_portfolio_response(db, orch, client_id)


@router.get("/{client_id}/performance", response_model=PortfolioPerformanceResponse)
def get_portfolio_performance(
    client_id: str,
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> PortfolioPerformanceResponse:
    orch.client_agent.get_client(db, client_id)
    market = orch.get_current_market()
    perf = orch.analytics.get_client_performance(db, client_id, market.prices)
    if not perf:
        raise PortfolioNotFoundError(f"Portfolio performance unavailable for '{client_id}'")
    return PortfolioPerformanceResponse(**perf)
