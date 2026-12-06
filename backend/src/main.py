"""FastAPI entrypoint for WealthOS with lifespan initialization, exception handlers, and request logging."""

import os
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.src.api.deps import get_orchestrator
from backend.src.api.routes_analytics import router as analytics_router
from backend.src.api.routes_clients import router as clients_router
from backend.src.api.routes_compliance import router as compliance_router
from backend.src.api.routes_market import router as market_router
from backend.src.api.routes_portfolios import router as portfolios_router
from backend.src.api.routes_simulation import router as simulation_router
from backend.src.api.routes_trades import router as trades_router
from backend.src.core.config import get_settings
from backend.src.core.exceptions import WealthOSError
from backend.src.core.logging import get_logger
from backend.src.database.orm import ClientORM, MarketDataORM, SimulationRunORM
from backend.src.database.session import get_session_factory, init_db
from backend.src.models.domain import AssetClass, MarketConditionSnapshot, MarketRegime
from simulation.market_simulator import MarketSimulator

logger = get_logger("wealthos.api")


def _restore_latest_market_if_present() -> bool:
    """Restore latest simulation market timeline into orchestrator on restart."""
    factory = get_session_factory()
    db = factory()
    try:
        latest_sim = db.query(SimulationRunORM).order_by(SimulationRunORM.created_at.desc()).first()
        if latest_sim is None:
            return False
        sim = MarketSimulator(seed=latest_sim.seed, months=latest_sim.months)
        timeline = sim.generate()
        get_orchestrator().set_market_timeline(timeline)
        return True
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db()
    auto_bootstrap = os.getenv("WEALTHOS_AUTO_BOOTSTRAP", "true").lower() == "true"
    if auto_bootstrap:
        factory = get_session_factory()
        db = factory()
        try:
            client_count = db.query(ClientORM).count()
            sim_count = db.query(SimulationRunORM).count()
            if client_count == 0 or sim_count == 0:
                logger.info(
                    "Bootstrapping initial 50 clients and 24-month seeded simulation",
                    extra={"extra_fields": {"seed": settings.default_simulation_seed}},
                )
                get_orchestrator().run_simulation(
                    db=db,
                    seed=settings.default_simulation_seed,
                    months=settings.default_simulation_months,
                    client_count=settings.default_client_count,
                    reset_portfolios=True,
                )
            else:
                _restore_latest_market_if_present()
        finally:
            db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="WealthOS API",
        description="Autonomous Multi-Agent Portfolio Management & Risk Intelligence Platform",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        logger.info(
            "HTTP request processed",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "latency_ms": elapsed_ms,
                }
            },
        )
        return response

    @app.exception_handler(WealthOSError)
    async def wealthos_exception_handler(_request: Request, exc: WealthOSError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "message": exc.message,
                "details": exc.details,
            },
        )

    @app.get("/api/health", tags=["Health"])
    def health_check():
        return {"status": "ok", "service": "WealthOS", "version": "1.0.0"}

    app.include_router(clients_router)
    app.include_router(portfolios_router)
    app.include_router(market_router)
    app.include_router(trades_router)
    app.include_router(compliance_router)
    app.include_router(simulation_router)
    app.include_router(analytics_router)

    return app


app = create_app()
