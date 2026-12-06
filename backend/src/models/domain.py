"""Core domain enums and dataclasses representing WealthOS entities."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional


class AssetClass(str, Enum):
    EQUITY = "EQUITY"
    FIXED_INCOME = "FIXED_INCOME"
    CASH = "CASH"
    ALTERNATIVE = "ALTERNATIVE"


TRADEABLE_ASSETS: List[AssetClass] = [
    AssetClass.EQUITY,
    AssetClass.FIXED_INCOME,
    AssetClass.ALTERNATIVE,
]

ALL_ASSETS: List[AssetClass] = [
    AssetClass.EQUITY,
    AssetClass.FIXED_INCOME,
    AssetClass.CASH,
    AssetClass.ALTERNATIVE,
]

ASSET_TICKERS: Dict[AssetClass, str] = {
    AssetClass.EQUITY: "EQ_GLOBAL",
    AssetClass.FIXED_INCOME: "FI_IG_BOND",
    AssetClass.CASH: "CASH_RESERVE",
    AssetClass.ALTERNATIVE: "ALT_REAL_AST",
}


class RiskTolerance(str, Enum):
    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    BALANCED = "BALANCED"
    GROWTH = "GROWTH"
    AGGRESSIVE = "AGGRESSIVE"


class InvestmentObjective(str, Enum):
    CAPITAL_PRESERVATION = "CAPITAL_PRESERVATION"
    INCOME = "INCOME"
    BALANCED_GROWTH = "BALANCED_GROWTH"
    WEALTH_ACCUMULATION = "WEALTH_ACCUMULATION"
    AGGRESSIVE_GROWTH = "AGGRESSIVE_GROWTH"


class MarketRegime(str, Enum):
    BULL = "BULL"
    NORMAL = "NORMAL"
    BEAR = "BEAR"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    SHOCK = "SHOCK"


class TradeAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class ComplianceStatus(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ViolationSeverity(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class ClientProfileData:
    client_id: str
    name: str
    risk_tolerance: RiskTolerance
    investment_objective: InvestmentObjective
    investment_horizon_years: int
    initial_capital: Decimal
    liquidity_requirement_pct: Decimal
    max_equity_pct: Decimal
    max_fixed_income_pct: Decimal
    max_alternative_pct: Decimal
    max_cash_pct: Decimal
    max_volatility_ceiling: Decimal
    max_drawdown_limit: Decimal
    restricted_assets: List[str] = field(default_factory=list)


@dataclass
class MarketConditionSnapshot:
    month_index: int
    timestamp: datetime
    regime: MarketRegime
    prices: Dict[AssetClass, Decimal]
    monthly_returns: Dict[AssetClass, float]
    annualized_volatility: Dict[AssetClass, float]
    trend_signals: Dict[AssetClass, float]
    stress_index: float
    covariance_matrix: List[List[float]]  # 3x3 for EQUITY, FIXED_INCOME, ALTERNATIVE
    expected_returns: Dict[AssetClass, float]


@dataclass
class HoldingState:
    asset_class: AssetClass
    ticker: str
    quantity: Decimal
    average_cost: Decimal
    current_price: Decimal
    market_value: Decimal
    unrealized_pnl: Decimal


@dataclass
class PortfolioSnapshot:
    client_id: str
    cash_balance: Decimal
    holdings: Dict[AssetClass, HoldingState]
    total_value: Decimal
    allocations: Dict[AssetClass, Decimal]
    realized_pnl: Decimal
    unrealized_pnl: Decimal


@dataclass
class RiskEvaluation:
    client_id: str
    portfolio_volatility: float
    herfindahl_concentration: float
    var_95_monthly: float
    var_99_monthly: float
    current_drawdown: float
    max_drawdown: float
    exposure_by_asset: Dict[str, float]
    violations: List[str]
    risk_reducing_actions: List[str]
    within_limits: bool


@dataclass
class ComplianceResult:
    decision_id: str
    tx_id: str
    client_id: str
    status: ComplianceStatus
    violation_category: Optional[str]
    severity: ViolationSeverity
    explanation: str
    rules_checked: List[str]
    payload_hash: str
    decided_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
