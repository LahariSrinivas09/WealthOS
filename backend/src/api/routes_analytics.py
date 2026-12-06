"""Analytics overview, risk, performance, and multi-agent monitoring endpoints."""

from typing import Any, Dict, List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.src.api.deps import get_db, get_orchestrator, verify_api_key
from backend.src.database.orm import PortfolioORM, SimulationRunORM
from backend.src.models.schemas import AnalyticsOverviewResponse
from backend.src.services.orchestrator import MultiAgentOrchestrator

router = APIRouter(prefix="/api", tags=["Analytics"], dependencies=[Depends(verify_api_key)])


@router.get("/analytics/overview", response_model=AnalyticsOverviewResponse)
def get_analytics_overview(
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> AnalyticsOverviewResponse:
    market = orch.get_current_market()
    overview = orch.analytics.get_system_overview(db, market)
    return AnalyticsOverviewResponse(**overview)


@router.get("/analytics/risk", response_model=Dict[str, Any])
def get_analytics_risk(
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    market = orch.get_current_market()
    clients = orch.client_agent.list_clients(db)
    per_client_risk: List[Dict[str, Any]] = []
    breaches = 0

    for c in clients:
        portfolio = db.query(PortfolioORM).filter(PortfolioORM.client_id == c.client_id).first()
        if portfolio is None:
            continue
        snap = orch.portfolio_engine.build_snapshot(db, c.client_id, market.prices)
        risk = orch.risk_agent.evaluate_portfolio(
            client=c,
            snapshot=snap,
            market=market,
            peak_value=float(portfolio.peak_value),
        )
        if not risk.within_limits:
            breaches += 1
        per_client_risk.append(
            {
                "client_id": c.client_id,
                "name": c.name,
                "risk_tolerance": c.risk_tolerance,
                "portfolio_volatility_pct": round(risk.portfolio_volatility * 100.0, 2),
                "max_volatility_ceiling_pct": round(float(c.max_volatility_ceiling) * 100.0, 2),
                "var_95_monthly_pct": round(risk.var_95_monthly * 100.0, 2),
                "var_99_monthly_pct": round(risk.var_99_monthly * 100.0, 2),
                "current_drawdown_pct": round(risk.current_drawdown * 100.0, 2),
                "herfindahl_concentration": risk.herfindahl_concentration,
                "within_limits": risk.within_limits,
                "violations": risk.violations,
                "risk_reducing_actions": risk.risk_reducing_actions,
            }
        )

    avg_vol = (
        round(sum(x["portfolio_volatility_pct"] for x in per_client_risk) / len(per_client_risk), 2)
        if per_client_risk
        else 0.0
    )
    avg_var95 = (
        round(sum(x["var_95_monthly_pct"] for x in per_client_risk) / len(per_client_risk), 2)
        if per_client_risk
        else 0.0
    )
    return {
        "market_regime": market.regime.value,
        "stress_index": market.stress_index,
        "accounts_evaluated": len(per_client_risk),
        "accounts_with_risk_warnings": breaches,
        "avg_portfolio_volatility_pct": avg_vol,
        "avg_var_95_monthly_pct": avg_var95,
        "clients": per_client_risk,
    }


@router.get("/analytics/performance", response_model=Dict[str, Any])
def get_analytics_performance(
    db: Session = Depends(get_db),
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    market = orch.get_current_market()
    clients = orch.client_agent.list_clients(db)
    latest_sim = db.query(SimulationRunORM).order_by(SimulationRunORM.created_at.desc()).first()

    client_perf: List[Dict[str, Any]] = []
    for c in clients:
        perf = orch.analytics.get_client_performance(
            db,
            c.client_id,
            market.prices,
            latest_simulation_id=latest_sim.simulation_id if latest_sim else None,
        )
        client_perf.append(
            {
                "client_id": c.client_id,
                "name": c.name,
                "risk_tolerance": c.risk_tolerance,
                "initial_value": float(perf["initial_value"]),
                "current_value": float(perf["current_value"]),
                "total_return_pct": perf["total_return_pct"],
                "annualized_return_pct": perf["annualized_return_pct"],
                "annualized_volatility_pct": perf["annualized_volatility_pct"],
                "sharpe_ratio": perf["sharpe_ratio"],
                "max_drawdown_pct": perf["max_drawdown_pct"],
                "portfolio_turnover_pct": perf["portfolio_turnover_pct"],
                "total_transaction_costs": float(perf["total_transaction_costs"]),
            }
        )

    return {
        "latest_simulation_id": latest_sim.simulation_id if latest_sim else None,
        "monthly_summary": latest_sim.monthly_summary if latest_sim else [],
        "clients": client_perf,
    }


@router.get("/agents/status", response_model=Dict[str, Any])
def get_agents_status(
    orch: MultiAgentOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    return {
        "agents": orch.get_agent_statuses(),
        "market_regime": orch.get_current_market().regime.value,
        "month_index": orch.get_current_market().month_index,
    }
