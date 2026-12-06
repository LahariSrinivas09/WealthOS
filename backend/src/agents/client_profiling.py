"""Agent 1: Client Profiling Agent - registration, policy validation, and 50 synthetic client profiles."""

import time
import uuid
from decimal import Decimal
from typing import Dict, List, Tuple
from sqlalchemy.orm import Session

from backend.src.agents.base import BaseAgent
from backend.src.core.decimal_utils import q_money, q_pct
from backend.src.core.exceptions import ClientNotFoundError, InvalidClientProfileError
from backend.src.database.orm import AuditLogORM, ClientORM, PortfolioORM
from backend.src.models.domain import InvestmentObjective, RiskTolerance
from backend.src.models.schemas import ClientCreateRequest


# Archetype definitions used to deterministically synthesize 50 realistic, varied client accounts
_ARCHETYPES: List[Dict[str, object]] = [
    {
        "risk": RiskTolerance.CONSERVATIVE,
        "objective": InvestmentObjective.CAPITAL_PRESERVATION,
        "horizon_range": (2, 6),
        "capital_base": 450000,
        "liquidity": Decimal("0.1500"),
        "max_eq": Decimal("0.2500"),
        "max_fi": Decimal("0.8000"),
        "max_alt": Decimal("0.1000"),
        "max_cash": Decimal("1.0000"),
        "max_vol": Decimal("0.0850"),
        "max_dd": Decimal("0.1000"),
        "restricted_pool": [["ALTERNATIVE"], ["ALTERNATIVE"], []],
    },
    {
        "risk": RiskTolerance.MODERATE,
        "objective": InvestmentObjective.INCOME,
        "horizon_range": (4, 10),
        "capital_base": 750000,
        "liquidity": Decimal("0.1000"),
        "max_eq": Decimal("0.4500"),
        "max_fi": Decimal("0.7000"),
        "max_alt": Decimal("0.1500"),
        "max_cash": Decimal("1.0000"),
        "max_vol": Decimal("0.1150"),
        "max_dd": Decimal("0.1500"),
        "restricted_pool": [[], ["ALTERNATIVE"], []],
    },
    {
        "risk": RiskTolerance.BALANCED,
        "objective": InvestmentObjective.BALANCED_GROWTH,
        "horizon_range": (7, 15),
        "capital_base": 1200000,
        "liquidity": Decimal("0.0800"),
        "max_eq": Decimal("0.6000"),
        "max_fi": Decimal("0.5500"),
        "max_alt": Decimal("0.2000"),
        "max_cash": Decimal("1.0000"),
        "max_vol": Decimal("0.1450"),
        "max_dd": Decimal("0.2000"),
        "restricted_pool": [[], [], ["ALTERNATIVE"]],
    },
    {
        "risk": RiskTolerance.GROWTH,
        "objective": InvestmentObjective.WEALTH_ACCUMULATION,
        "horizon_range": (10, 20),
        "capital_base": 2000000,
        "liquidity": Decimal("0.0500"),
        "max_eq": Decimal("0.7500"),
        "max_fi": Decimal("0.4500"),
        "max_alt": Decimal("0.2500"),
        "max_cash": Decimal("1.0000"),
        "max_vol": Decimal("0.1850"),
        "max_dd": Decimal("0.2600"),
        "restricted_pool": [[], [], []],
    },
    {
        "risk": RiskTolerance.AGGRESSIVE,
        "objective": InvestmentObjective.AGGRESSIVE_GROWTH,
        "horizon_range": (15, 30),
        "capital_base": 3200000,
        "liquidity": Decimal("0.0500"),
        "max_eq": Decimal("0.8500"),
        "max_fi": Decimal("0.3500"),
        "max_alt": Decimal("0.3000"),
        "max_cash": Decimal("1.0000"),
        "max_vol": Decimal("0.2300"),
        "max_dd": Decimal("0.3500"),
        "restricted_pool": [[], [], []],
    },
]

_SYNTHETIC_INSTITUTIONAL_PREFIXES = [
    "Aurelia", "Meridian", "Vanguardia", "crestwood", "Solstice",
    "Northstar", "Halcyon", "Kestrel", "Boreal", "Veridian",
]


class ClientProfilingAgent(BaseAgent):
    """Manages client registration, profile completeness validation, and isolated account creation."""

    def __init__(self) -> None:
        super().__init__(
            name="ClientProfilingAgent",
            responsibility="Register clients, validate investment policy constraints, and maintain isolated account profiles.",
        )

    def validate_profile(self, req: ClientCreateRequest) -> None:
        if req.initial_capital <= Decimal("0"):
            raise InvalidClientProfileError("initial_capital must be strictly positive")
        if req.liquidity_requirement_pct > req.max_cash_pct:
            raise InvalidClientProfileError("liquidity_requirement_pct cannot exceed max_cash_pct")
        total_max = req.max_equity_pct + req.max_fixed_income_pct + req.max_alternative_pct + req.max_cash_pct
        if total_max < Decimal("1.0"):
            raise InvalidClientProfileError("Policy upper bounds cannot sum to less than 1.0")
        # Ensure non-restricted asset bounds + max_cash >= 1.0 so a feasible portfolio always exists
        restricted = {r.upper() for r in req.restricted_assets}
        avail_max = req.max_cash_pct
        if "EQUITY" not in restricted:
            avail_max += req.max_equity_pct
        if "FIXED_INCOME" not in restricted:
            avail_max += req.max_fixed_income_pct
        if "ALTERNATIVE" not in restricted:
            avail_max += req.max_alternative_pct
        if avail_max < Decimal("1.0"):
            raise InvalidClientProfileError(
                "Unrestricted asset allocation ceilings are insufficient to allocate 100% of capital"
            )

    def register_client(self, db: Session, req: ClientCreateRequest) -> ClientORM:
        start = time.perf_counter()
        try:
            self.validate_profile(req)
            client_id = req.client_id or f"CLI-{uuid.uuid4().hex[:8].upper()}"
            existing = db.query(ClientORM).filter(ClientORM.client_id == client_id).first()
            if existing is not None:
                raise InvalidClientProfileError(f"Client ID '{client_id}' already exists")

            capital = q_money(req.initial_capital)
            client = ClientORM(
                client_id=client_id,
                name=req.name.strip(),
                risk_tolerance=req.risk_tolerance.value,
                investment_objective=req.investment_objective.value,
                investment_horizon_years=req.investment_horizon_years,
                initial_capital=capital,
                liquidity_requirement_pct=q_pct(req.liquidity_requirement_pct),
                max_equity_pct=q_pct(req.max_equity_pct),
                max_fixed_income_pct=q_pct(req.max_fixed_income_pct),
                max_alternative_pct=q_pct(req.max_alternative_pct),
                max_cash_pct=q_pct(req.max_cash_pct),
                max_volatility_ceiling=q_pct(req.max_volatility_ceiling),
                max_drawdown_limit=q_pct(req.max_drawdown_limit),
                restricted_assets=[r.upper() for r in req.restricted_assets],
            )
            portfolio = PortfolioORM(
                portfolio_id=f"PORT-{client_id}",
                client_id=client_id,
                cash_balance=capital,
                realized_pnl=Decimal("0.00"),
                total_transaction_costs=Decimal("0.00"),
                cumulative_turnover_notional=Decimal("0.00"),
                peak_value=capital,
            )
            db.add(client)
            db.add(portfolio)
            db.add(
                AuditLogORM(
                    event_type="CLIENT_REGISTERED",
                    agent_name=self.metrics.name,
                    client_id=client_id,
                    outcome="SUCCESS",
                    details={
                        "risk_tolerance": req.risk_tolerance.value,
                        "objective": req.investment_objective.value,
                        "initial_capital": str(capital),
                    },
                )
            )
            db.commit()
            db.refresh(client)
            self._timed_record(
                start,
                success=True,
                summary={"client_id": client_id, "action": "REGISTER", "risk": req.risk_tolerance.value},
            )
            return client
        except Exception:
            db.rollback()
            self._timed_record(start, success=False)
            raise

    def get_client(self, db: Session, client_id: str) -> ClientORM:
        client = db.query(ClientORM).filter(ClientORM.client_id == client_id).first()
        if client is None:
            raise ClientNotFoundError(f"Client '{client_id}' not found")
        return client

    def list_clients(self, db: Session) -> List[ClientORM]:
        return db.query(ClientORM).order_by(ClientORM.client_id.asc()).all()

    def seed_synthetic_clients(self, db: Session, count: int = 50) -> List[ClientORM]:
        """Deterministically initialize `count` isolated synthetic client accounts if not already present."""
        existing = self.list_clients(db)
        if len(existing) >= count:
            return existing[:count]

        existing_ids = {c.client_id for c in existing}
        created: List[ClientORM] = list(existing)

        for idx in range(1, count + 1):
            client_id = f"CLI-{idx:03d}"
            if client_id in existing_ids:
                continue

            arch = _ARCHETYPES[(idx - 1) % len(_ARCHETYPES)]
            prefix = _SYNTHETIC_INSTITUTIONAL_PREFIXES[(idx - 1) % len(_SYNTHETIC_INSTITUTIONAL_PREFIXES)].title()
            cohort = (idx - 1) // len(_SYNTHETIC_INSTITUTIONAL_PREFIXES) + 1
            capital_multiplier = Decimal(str(0.75 + 0.15 * (idx % 7)))
            capital = q_money(Decimal(str(arch["capital_base"])) * capital_multiplier)

            h_min, h_max = arch["horizon_range"]  # type: ignore[misc]
            horizon = h_min + (idx % (h_max - h_min + 1))

            restricted_pool: List[List[str]] = arch["restricted_pool"]  # type: ignore[assignment]
            restricted = list(restricted_pool[idx % len(restricted_pool)])

            # Guarantee one client explicitly restricts EQUITY (mandate edge case)
            if idx == 41:
                restricted = ["EQUITY", "ALTERNATIVE"]
                max_eq = Decimal("0.0000")
                max_fi = Decimal("0.9000")
                max_alt = Decimal("0.0000")
            else:
                max_eq = arch["max_eq"]  # type: ignore[assignment]
                max_fi = arch["max_fi"]  # type: ignore[assignment]
                max_alt = arch["max_alt"]  # type: ignore[assignment]

            req = ClientCreateRequest(
                client_id=client_id,
                name=f"{prefix} Mandate {cohort}-{idx:02d}",
                risk_tolerance=arch["risk"],  # type: ignore[arg-type]
                investment_objective=arch["objective"],  # type: ignore[arg-type]
                investment_horizon_years=horizon,
                initial_capital=capital,
                liquidity_requirement_pct=arch["liquidity"],  # type: ignore[arg-type]
                max_equity_pct=max_eq,
                max_fixed_income_pct=max_fi,
                max_alternative_pct=max_alt,
                max_cash_pct=arch["max_cash"],  # type: ignore[arg-type]
                max_volatility_ceiling=arch["max_vol"],  # type: ignore[arg-type]
                max_drawdown_limit=arch["max_dd"],  # type: ignore[arg-type]
                restricted_assets=restricted,
            )
            created.append(self.register_client(db, req))

        return sorted(created, key=lambda c: c.client_id)
