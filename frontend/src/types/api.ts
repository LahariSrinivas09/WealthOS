export type AssetClass = "EQUITY" | "FIXED_INCOME" | "CASH" | "ALTERNATIVE";
export type RiskTolerance = "CONSERVATIVE" | "MODERATE" | "BALANCED" | "GROWTH" | "AGGRESSIVE";
export type TradeAction = "BUY" | "SELL";
export type ComplianceStatus = "APPROVED" | "REJECTED";

export interface AnalyticsOverview {
  total_aum: number;
  initial_aum: number;
  managed_accounts: number;
  overall_return_pct: number;
  total_transactions: number;
  executed_transactions: number;
  rejected_transactions: number;
  compliance_violations_count: number;
  compliance_breaches_executed: number;
  current_market_regime: string;
  current_month_index: number;
  stress_index: number;
  latest_simulation_id: string | null;
}

export interface ClientProfile {
  client_id: string;
  name: string;
  risk_tolerance: RiskTolerance;
  investment_objective: string;
  investment_horizon_years: number;
  initial_capital: number;
  liquidity_requirement_pct: number;
  max_equity_pct: number;
  max_fixed_income_pct: number;
  max_alternative_pct: number;
  max_cash_pct: number;
  max_volatility_ceiling: number;
  max_drawdown_limit: number;
  restricted_assets: string[];
  created_at: string;
}

export interface HoldingItem {
  asset_class: AssetClass;
  ticker: string;
  quantity: number;
  average_cost: number;
  current_price: number;
  market_value: number;
  unrealized_pnl: number;
  weight: number;
}

export interface PortfolioSummary {
  client_id: string;
  client_name: string;
  risk_tolerance: RiskTolerance;
  investment_objective: string;
  cash_balance: number;
  invested_value: number;
  total_value: number;
  realized_pnl: number;
  unrealized_pnl: number;
  cumulative_return_pct: number;
  allocations: Record<AssetClass, number>;
  holdings: HoldingItem[];
  updated_at: string;
}

export interface MonthlyValuationPoint {
  month_index: number;
  total_value: number;
  cash_balance: number;
  monthly_return_pct: number;
  cumulative_return_pct: number;
  drawdown_pct: number;
  portfolio_volatility_pct: number;
  allocations: Record<string, number>;
}

export interface PortfolioPerformance {
  client_id: string;
  initial_value: number;
  current_value: number;
  total_return_pct: number;
  annualized_return_pct: number;
  annualized_volatility_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  var_95_monthly_pct: number;
  var_99_monthly_pct: number;
  total_transaction_costs: number;
  portfolio_turnover_pct: number;
  monthly_valuations: MonthlyValuationPoint[];
}

export interface MarketPoint {
  month_index: number;
  timestamp: string;
  regime: string;
  stress_index: number;
  prices: Record<AssetClass, number>;
  monthly_returns: Record<AssetClass, number>;
  annualized_volatility: Record<AssetClass, number>;
  trend_signals: Record<AssetClass, number>;
}

export interface ComplianceDecision {
  decision_id: string;
  tx_id: string;
  client_id: string;
  status: ComplianceStatus;
  violation_category: string | null;
  severity: string;
  explanation: string;
  rules_checked: string[];
  decided_at: string;
}

export interface TradeRecord {
  tx_id: string;
  client_id: string;
  action: TradeAction;
  asset_class: AssetClass;
  quantity: number;
  execution_price: number;
  notional_amount: number;
  transaction_cost: number;
  status: string;
  compliance_decision_id: string | null;
  rationale: string | null;
  executed_at: string;
}

export interface AgentStatus {
  name: string;
  responsibility: string;
  status: string;
  invocations: number;
  successes: number;
  failures: number;
  avg_latency_ms: number;
  last_run_at: string | null;
  recent_decisions: Array<Record<string, unknown>>;
}

export interface RiskAnalyticsResponse {
  market_regime: string;
  stress_index: number;
  accounts_evaluated: number;
  accounts_with_risk_warnings: number;
  avg_portfolio_volatility_pct: number;
  avg_var_95_monthly_pct: number;
  clients: Array<{
    client_id: string;
    name: string;
    risk_tolerance: RiskTolerance;
    portfolio_volatility_pct: number;
    max_volatility_ceiling_pct: number;
    var_95_monthly_pct: number;
    var_99_monthly_pct: number;
    current_drawdown_pct: number;
    herfindahl_concentration: number;
    within_limits: boolean;
    violations: string[];
    risk_reducing_actions: string[];
  }>;
}

export interface PerformanceAnalyticsResponse {
  latest_simulation_id: string | null;
  monthly_summary: Array<{
    month_index: number;
    regime: string;
    stress_index: number;
    aggregate_aum: number;
    aggregate_return_pct: number;
    trades_proposed: number;
    trades_executed: number;
    trades_rejected: number;
    prices: Record<string, number>;
  }>;
  clients: Array<{
    client_id: string;
    name: string;
    risk_tolerance: RiskTolerance;
    initial_value: number;
    current_value: number;
    total_return_pct: number;
    annualized_return_pct: number;
    annualized_volatility_pct: number;
    sharpe_ratio: number;
    max_drawdown_pct: number;
    portfolio_turnover_pct: number;
    total_transaction_costs: number;
  }>;
}

export interface SimulationSummary {
  simulation_id: string;
  seed: number;
  months: number;
  client_count: number;
  status: string;
  initial_aum: number;
  final_aum: number;
  aggregate_return_pct: number;
  avg_sharpe_ratio: number;
  worst_max_drawdown_pct: number;
  total_trades_proposed: number;
  total_trades_executed: number;
  total_trades_rejected: number;
  compliance_breaches_executed: number;
  total_transaction_costs: number;
  execution_time_seconds: number;
  created_at: string;
  monthly_summary: PerformanceAnalyticsResponse["monthly_summary"];
  client_results: Array<{
    client_id: string;
    name: string;
    risk_tolerance: string;
    initial_value: number;
    final_value: number;
    total_return_pct: number;
    sharpe_ratio: number;
    max_drawdown_pct: number;
    volatility_pct: number;
    turnover_pct: number;
  }>;
}

export interface AuditLogEntry {
  id: number;
  event_type: string;
  agent_name: string;
  client_id: string | null;
  tx_id: string | null;
  outcome: string;
  details: Record<string, unknown>;
  created_at: string;
}
