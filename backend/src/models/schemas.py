"""Pydantic v2 request and response schemas for all FastAPI endpoints."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

from backend.src.models.domain import (
    AssetClass,
    ComplianceStatus,
    InvestmentObjective,
    MarketRegime,
    RiskTolerance,
    TradeAction,
    ViolationSeverity,
)


class ClientCreateRequest(BaseModel):
    client_id: Optional[str] = Field(default=None, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    risk_tolerance: RiskTolerance
    investment_objective: InvestmentObjective
    investment_horizon_years: int = Field(..., ge=1, le=50)
    initial_capital: Decimal = Field(..., gt=Decimal("0"))
    liquidity_requirement_pct: Decimal = Field(default=Decimal("0.05"), ge=Decimal("0"), le=Decimal("1"))
    max_equity_pct: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    max_fixed_income_pct: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    max_alternative_pct: Decimal = Field(..., ge=Decimal("0"), le=Decimal("1"))
    max_cash_pct: Decimal = Field(default=Decimal("1.0"), ge=Decimal("0"), le=Decimal("1"))
    max_volatility_ceiling: Decimal = Field(default=Decimal("0.20"), gt=Decimal("0"), le=Decimal("1"))
    max_drawdown_limit: Decimal = Field(default=Decimal("0.25"), gt=Decimal("0"), le=Decimal("1"))
    restricted_assets: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_policy_feasibility(self) -> "ClientCreateRequest":
        max_non_cash = self.max_equity_pct + self.max_fixed_income_pct + self.max_alternative_pct
        if self.liquidity_requirement_pct > self.max_cash_pct:
            raise ValueError("liquidity_requirement_pct cannot exceed max_cash_pct")
        if max_non_cash + self.max_cash_pct < Decimal("1"):
            raise ValueError("Sum of maximum allocations across asset classes must be >= 1.0")
        return self


class ClientResponse(BaseModel):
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
    restricted_assets: List[str]
    created_at: datetime


class HoldingResponse(BaseModel):
    asset_class: AssetClass
    ticker: str
    quantity: Decimal
    average_cost: Decimal
    current_price: Decimal
    market_value: Decimal
    unrealized_pnl: Decimal
    weight: Decimal


class PortfolioResponse(BaseModel):
    client_id: str
    client_name: str
    risk_tolerance: RiskTolerance
    investment_objective: InvestmentObjective
    cash_balance: Decimal
    invested_value: Decimal
    total_value: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    cumulative_return_pct: float
    allocations: Dict[str, Decimal]
    holdings: List[HoldingResponse]
    updated_at: datetime


class PortfolioPerformanceResponse(BaseModel):
    client_id: str
    initial_value: Decimal
    current_value: Decimal
    total_return_pct: float
    annualized_return_pct: float
    annualized_volatility_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    var_95_monthly_pct: float
    var_99_monthly_pct: float
    total_transaction_costs: Decimal
    portfolio_turnover_pct: float
    monthly_valuations: List[Dict[str, Any]]


class MarketPointResponse(BaseModel):
    month_index: int
    timestamp: datetime
    regime: MarketRegime
    stress_index: float
    prices: Dict[str, Decimal]
    monthly_returns: Dict[str, float]
    annualized_volatility: Dict[str, float]
    trend_signals: Dict[str, float]


class TradeProposeRequest(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=32)
    action: TradeAction
    asset_class: AssetClass
    quantity: Decimal = Field(..., gt=Decimal("0"))
    tx_id: Optional[str] = Field(default=None, max_length=64)
    rationale: Optional[str] = Field(default="Manual or strategy proposal", max_length=500)

    @field_validator("asset_class")
    @classmethod
    def check_tradeable_asset(cls, value: AssetClass) -> AssetClass:
        if value == AssetClass.CASH:
            raise ValueError("CASH is the settlement reserve; trade EQUITY, FIXED_INCOME, or ALTERNATIVE")
        return value


class TradeExecuteRequest(BaseModel):
    tx_id: str = Field(..., min_length=1, max_length=64)
    client_id: str = Field(..., min_length=1, max_length=32)
    action: TradeAction
    asset_class: AssetClass
    quantity: Decimal = Field(..., gt=Decimal("0"))
    rationale: Optional[str] = Field(default="Executed trade order", max_length=500)


class ComplianceValidateRequest(BaseModel):
    tx_id: Optional[str] = Field(default=None, max_length=64)
    client_id: str = Field(..., min_length=1, max_length=32)
    action: TradeAction
    asset_class: AssetClass
    quantity: Decimal = Field(..., gt=Decimal("0"))


class ComplianceDecisionResponse(BaseModel):
    decision_id: str
    tx_id: str
    client_id: str
    status: ComplianceStatus
    violation_category: Optional[str]
    severity: ViolationSeverity
    explanation: str
    rules_checked: List[str]
    decided_at: datetime


class TradeRecordResponse(BaseModel):
    tx_id: str
    client_id: str
    action: TradeAction
    asset_class: AssetClass
    quantity: Decimal
    execution_price: Decimal
    notional_amount: Decimal
    transaction_cost: Decimal
    status: str
    compliance_decision_id: Optional[str]
    rationale: Optional[str]
    executed_at: datetime


class TradeProposalResponse(BaseModel):
    tx_id: str
    client_id: str
    action: TradeAction
    asset_class: AssetClass
    quantity: Decimal
    estimated_price: Decimal
    estimated_notional: Decimal
    estimated_cost: Decimal
    compliance_decision: ComplianceDecisionResponse


class SimulationRunRequest(BaseModel):
    seed: int = Field(default=42, ge=0, le=999999999)
    months: int = Field(default=24, ge=1, le=60)
    client_count: int = Field(default=50, ge=1, le=200)
    rebalance_threshold: float = Field(default=0.03, ge=0.0, le=0.25)


class SimulationSummaryResponse(BaseModel):
    simulation_id: str
    seed: int
    months: int
    client_count: int
    status: str
    initial_aum: Decimal
    final_aum: Decimal
    aggregate_return_pct: float
    avg_sharpe_ratio: float
    worst_max_drawdown_pct: float
    total_trades_proposed: int
    total_trades_executed: int
    total_trades_rejected: int
    compliance_breaches_executed: int
    failed_operations_count: int = 0
    failures: List[Dict[str, Any]] = Field(default_factory=list)
    total_transaction_costs: Decimal
    execution_time_seconds: float
    created_at: datetime
    monthly_summary: List[Dict[str, Any]]
    client_results: List[Dict[str, Any]] = Field(default_factory=list)


class AnalyticsOverviewResponse(BaseModel):
    total_aum: Decimal
    initial_aum: Decimal
    managed_accounts: int
    overall_return_pct: float
    total_transactions: int
    executed_transactions: int
    rejected_transactions: int
    compliance_violations_count: int
    compliance_breaches_executed: int
    current_market_regime: str
    current_month_index: int
    stress_index: float
    latest_simulation_id: Optional[str]


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
