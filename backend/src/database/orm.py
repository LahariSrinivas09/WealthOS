"""Normalized SQLAlchemy ORM models for WealthOS with database-level financial integrity constraints."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class ClientORM(Base):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("initial_capital > 0", name="ck_client_initial_capital_pos"),
        CheckConstraint("investment_horizon_years >= 1", name="ck_client_horizon_pos"),
        CheckConstraint("liquidity_requirement_pct >= 0 AND liquidity_requirement_pct <= max_cash_pct", name="ck_client_liq_le_max_cash"),
        CheckConstraint("max_equity_pct >= 0 AND max_equity_pct <= 1", name="ck_client_max_eq_bounds"),
        CheckConstraint("max_fixed_income_pct >= 0 AND max_fixed_income_pct <= 1", name="ck_client_max_fi_bounds"),
        CheckConstraint("max_alternative_pct >= 0 AND max_alternative_pct <= 1", name="ck_client_max_alt_bounds"),
        CheckConstraint("max_cash_pct >= 0 AND max_cash_pct <= 1", name="ck_client_max_cash_bounds"),
        CheckConstraint("max_volatility_ceiling > 0", name="ck_client_max_vol_pos"),
        CheckConstraint("max_drawdown_limit > 0", name="ck_client_max_dd_pos"),
    )

    client_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    risk_tolerance: Mapped[str] = mapped_column(String(32), nullable=False)
    investment_objective: Mapped[str] = mapped_column(String(48), nullable=False)
    investment_horizon_years: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    liquidity_requirement_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_equity_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_fixed_income_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_alternative_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_cash_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_volatility_ceiling: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    max_drawdown_limit: Mapped[Decimal] = mapped_column(Numeric(10, 4, asdecimal=True), nullable=False)
    restricted_assets: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    portfolio: Mapped["PortfolioORM"] = relationship(back_populates="client", uselist=False)


class PortfolioORM(Base):
    __tablename__ = "portfolios"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "client_id", name="uq_portfolio_id_client_id"),
        CheckConstraint("cash_balance >= 0", name="ck_portfolio_cash_nonneg"),
        CheckConstraint("total_transaction_costs >= 0", name="ck_portfolio_tx_costs_nonneg"),
        CheckConstraint("cumulative_turnover_notional >= 0", name="ck_portfolio_turnover_nonneg"),
        CheckConstraint("peak_value >= 0", name="ck_portfolio_peak_nonneg"),
    )

    portfolio_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), unique=True, nullable=False, index=True
    )
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), default=Decimal("0.00"), nullable=False)
    total_transaction_costs: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), default=Decimal("0.00"), nullable=False)
    cumulative_turnover_notional: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), default=Decimal("0.00"), nullable=False)
    peak_value: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    client: Mapped["ClientORM"] = relationship(back_populates="portfolio")
    holdings: Mapped[List["AssetHoldingORM"]] = relationship(back_populates="portfolio")


class AssetHoldingORM(Base):
    __tablename__ = "asset_holdings"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "asset_class", name="uq_portfolio_asset_class"),
        ForeignKeyConstraint(
            ["portfolio_id", "client_id"],
            ["portfolios.portfolio_id", "portfolios.client_id"],
            ondelete="RESTRICT",
            name="fk_holding_portfolio_client_match",
        ),
        CheckConstraint("quantity >= 0", name="ck_holding_qty_nonneg"),
        CheckConstraint("average_cost >= 0", name="ck_holding_avg_cost_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    ticker: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6, asdecimal=True), default=Decimal("0.000000"), nullable=False)
    average_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4, asdecimal=True), default=Decimal("0.0000"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    portfolio: Mapped["PortfolioORM"] = relationship(back_populates="holdings")


class MarketDataORM(Base):
    __tablename__ = "market_data"
    __table_args__ = (
        UniqueConstraint("simulation_id", "month_index", "asset_class", name="uq_sim_month_asset"),
        CheckConstraint("price > 0", name="ck_market_price_pos"),
        CheckConstraint("annualized_volatility >= 0", name="ck_market_vol_nonneg"),
        CheckConstraint("stress_index >= 0", name="ck_market_stress_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    month_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4, asdecimal=True), nullable=False)
    monthly_return: Mapped[float] = mapped_column(Float, nullable=False)
    annualized_volatility: Mapped[float] = mapped_column(Float, nullable=False)
    trend_signal: Mapped[float] = mapped_column(Float, nullable=False)
    stress_index: Mapped[float] = mapped_column(Float, nullable=False)


class ComplianceDecisionORM(Base):
    __tablename__ = "compliance_decisions"
    __table_args__ = (
        UniqueConstraint(
            "decision_id",
            "client_id",
            "action",
            "asset_class",
            "quantity",
            "status",
            name="uq_decision_identity_status",
        ),
        CheckConstraint("quantity > 0", name="ck_decision_qty_pos"),
        CheckConstraint("action IN ('BUY', 'SELL')", name="ck_decision_action_valid"),
        CheckConstraint("status IN ('APPROVED', 'REJECTED')", name="ck_decision_status_valid"),
    )

    decision_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    tx_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6, asdecimal=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    violation_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    rules_checked: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TransactionORM(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_tx_qty_pos"),
        CheckConstraint("execution_price > 0", name="ck_tx_price_pos"),
        CheckConstraint("notional_amount >= 0", name="ck_tx_notional_nonneg"),
        CheckConstraint("transaction_cost >= 0", name="ck_tx_cost_nonneg"),
        CheckConstraint("action IN ('BUY', 'SELL')", name="ck_tx_action_valid"),
        CheckConstraint("compliance_status = 'APPROVED'", name="ck_tx_requires_approved_compliance"),
        ForeignKeyConstraint(
            ["portfolio_id", "client_id"],
            ["portfolios.portfolio_id", "portfolios.client_id"],
            ondelete="RESTRICT",
            name="fk_tx_portfolio_client_match",
        ),
        ForeignKeyConstraint(
            ["compliance_decision_id", "client_id", "action", "asset_class", "quantity", "compliance_status"],
            [
                "compliance_decisions.decision_id",
                "compliance_decisions.client_id",
                "compliance_decisions.action",
                "compliance_decisions.asset_class",
                "compliance_decisions.quantity",
                "compliance_decisions.status",
            ],
            ondelete="RESTRICT",
            name="fk_tx_approved_decision_match",
        ),
    )

    tx_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    portfolio_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    compliance_decision_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    compliance_status: Mapped[str] = mapped_column(String(16), default="APPROVED", nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6, asdecimal=True), nullable=False)
    execution_price: Mapped[Decimal] = mapped_column(Numeric(18, 4, asdecimal=True), nullable=False)
    notional_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    transaction_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    simulation_id: Mapped[Optional[str]] = mapped_column(String(48), nullable=True, index=True)
    month_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLogORM(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(48), nullable=False)
    client_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    tx_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SimulationRunORM(Base):
    __tablename__ = "simulation_runs"

    simulation_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    months: Mapped[int] = mapped_column(Integer, nullable=False)
    client_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    initial_aum: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    final_aum: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    aggregate_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    avg_sharpe_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    worst_max_drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)
    total_trades_proposed: Mapped[int] = mapped_column(Integer, nullable=False)
    total_trades_executed: Mapped[int] = mapped_column(Integer, nullable=False)
    total_trades_rejected: Mapped[int] = mapped_column(Integer, nullable=False)
    compliance_breaches_executed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_operations_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failures: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    total_transaction_costs: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    execution_time_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    monthly_summary: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    client_results: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PortfolioMonthlySnapshotORM(Base):
    __tablename__ = "portfolio_monthly_snapshots"
    __table_args__ = (
        UniqueConstraint("simulation_id", "client_id", "month_index", name="uq_snap_sim_client_month"),
        CheckConstraint("total_value >= 0", name="ck_snap_total_nonneg"),
        CheckConstraint("cash_balance >= 0", name="ck_snap_cash_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    month_index: Mapped[int] = mapped_column(Integer, nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    monthly_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    cumulative_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)
    portfolio_volatility_pct: Mapped[float] = mapped_column(Float, nullable=False)
    allocations: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class CashYieldAccrualORM(Base):
    __tablename__ = "cash_yield_accruals"
    __table_args__ = (
        UniqueConstraint("simulation_id", "client_id", "month_index", name="uq_cash_yield_sim_client_month"),
        CheckConstraint("interest_amount >= 0", name="ck_cash_yield_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("clients.client_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    month_index: Mapped[int] = mapped_column(Integer, nullable=False)
    interest_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2, asdecimal=True), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
