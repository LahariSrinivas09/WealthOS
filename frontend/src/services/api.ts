import {
  AgentStatus,
  AnalyticsOverview,
  AssetClass,
  AuditLogEntry,
  ClientProfile,
  ComplianceDecision,
  HoldingItem,
  MarketPoint,
  MonthlyValuationPoint,
  PerformanceAnalyticsResponse,
  PortfolioPerformance,
  PortfolioSummary,
  RiskAnalyticsResponse,
  SimulationSummary,
  TradeAction,
  TradeRecord,
} from "../types/api";

const BASE = import.meta.env.VITE_API_BASE_URL || "";

/**
 * Strictly parse API numeric fields (including Pydantic Decimal strings) without
 * silently converting invalid/missing values to zero or propagating NaN.
 */
export function parseFiniteNumber(value: unknown, field: string): number {
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new Error(`Non-finite numeric value received for '${field}'`);
    }
    return value;
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (trimmed === "") {
      throw new Error(`Empty numeric string received for '${field}'`);
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed)) {
      throw new Error(`Invalid numeric string '${value}' received for '${field}'`);
    }
    return parsed;
  }
  throw new Error(`Expected numeric value for '${field}', got ${value === null ? "null" : typeof value}`);
}

function normalizeNumericRecord<K extends string>(
  raw: unknown,
  field: string
): Record<K, number> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error(`Expected numeric map object for '${field}'`);
  }
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(raw)) {
    out[k] = parseFiniteNumber(v, `${field}.${k}`);
  }
  return out as Record<K, number>;
}

function normalizeOverview(raw: AnalyticsOverview): AnalyticsOverview {
  return {
    ...raw,
    total_aum: parseFiniteNumber(raw.total_aum, "overview.total_aum"),
    initial_aum: parseFiniteNumber(raw.initial_aum, "overview.initial_aum"),
    managed_accounts: parseFiniteNumber(raw.managed_accounts, "overview.managed_accounts"),
    overall_return_pct: parseFiniteNumber(raw.overall_return_pct, "overview.overall_return_pct"),
    total_transactions: parseFiniteNumber(raw.total_transactions, "overview.total_transactions"),
    executed_transactions: parseFiniteNumber(raw.executed_transactions, "overview.executed_transactions"),
    rejected_transactions: parseFiniteNumber(raw.rejected_transactions, "overview.rejected_transactions"),
    compliance_violations_count: parseFiniteNumber(
      raw.compliance_violations_count,
      "overview.compliance_violations_count"
    ),
    compliance_breaches_executed: parseFiniteNumber(
      raw.compliance_breaches_executed,
      "overview.compliance_breaches_executed"
    ),
    current_month_index: parseFiniteNumber(raw.current_month_index, "overview.current_month_index"),
    stress_index: parseFiniteNumber(raw.stress_index, "overview.stress_index"),
  };
}

function normalizeClient(raw: ClientProfile): ClientProfile {
  return {
    ...raw,
    investment_horizon_years: parseFiniteNumber(raw.investment_horizon_years, "client.investment_horizon_years"),
    initial_capital: parseFiniteNumber(raw.initial_capital, "client.initial_capital"),
    liquidity_requirement_pct: parseFiniteNumber(
      raw.liquidity_requirement_pct,
      "client.liquidity_requirement_pct"
    ),
    max_equity_pct: parseFiniteNumber(raw.max_equity_pct, "client.max_equity_pct"),
    max_fixed_income_pct: parseFiniteNumber(raw.max_fixed_income_pct, "client.max_fixed_income_pct"),
    max_alternative_pct: parseFiniteNumber(raw.max_alternative_pct, "client.max_alternative_pct"),
    max_cash_pct: parseFiniteNumber(raw.max_cash_pct, "client.max_cash_pct"),
    max_volatility_ceiling: parseFiniteNumber(raw.max_volatility_ceiling, "client.max_volatility_ceiling"),
    max_drawdown_limit: parseFiniteNumber(raw.max_drawdown_limit, "client.max_drawdown_limit"),
  };
}

function normalizeHolding(raw: HoldingItem): HoldingItem {
  return {
    ...raw,
    quantity: parseFiniteNumber(raw.quantity, "holding.quantity"),
    average_cost: parseFiniteNumber(raw.average_cost, "holding.average_cost"),
    current_price: parseFiniteNumber(raw.current_price, "holding.current_price"),
    market_value: parseFiniteNumber(raw.market_value, "holding.market_value"),
    unrealized_pnl: parseFiniteNumber(raw.unrealized_pnl, "holding.unrealized_pnl"),
    weight: parseFiniteNumber(raw.weight, "holding.weight"),
  };
}

function normalizePortfolio(raw: PortfolioSummary): PortfolioSummary {
  return {
    ...raw,
    cash_balance: parseFiniteNumber(raw.cash_balance, "portfolio.cash_balance"),
    invested_value: parseFiniteNumber(raw.invested_value, "portfolio.invested_value"),
    total_value: parseFiniteNumber(raw.total_value, "portfolio.total_value"),
    realized_pnl: parseFiniteNumber(raw.realized_pnl, "portfolio.realized_pnl"),
    unrealized_pnl: parseFiniteNumber(raw.unrealized_pnl, "portfolio.unrealized_pnl"),
    cumulative_return_pct: parseFiniteNumber(raw.cumulative_return_pct, "portfolio.cumulative_return_pct"),
    allocations: normalizeNumericRecord<AssetClass>(raw.allocations, "portfolio.allocations"),
    holdings: (raw.holdings || []).map(normalizeHolding),
  };
}

function normalizeMonthlyValuation(raw: MonthlyValuationPoint): MonthlyValuationPoint {
  return {
    ...raw,
    month_index: parseFiniteNumber(raw.month_index, "valuation.month_index"),
    total_value: parseFiniteNumber(raw.total_value, "valuation.total_value"),
    cash_balance: parseFiniteNumber(raw.cash_balance, "valuation.cash_balance"),
    monthly_return_pct: parseFiniteNumber(raw.monthly_return_pct, "valuation.monthly_return_pct"),
    cumulative_return_pct: parseFiniteNumber(raw.cumulative_return_pct, "valuation.cumulative_return_pct"),
    drawdown_pct: parseFiniteNumber(raw.drawdown_pct, "valuation.drawdown_pct"),
    portfolio_volatility_pct: parseFiniteNumber(
      raw.portfolio_volatility_pct,
      "valuation.portfolio_volatility_pct"
    ),
    allocations: normalizeNumericRecord<string>(raw.allocations, "valuation.allocations"),
  };
}

function normalizePortfolioPerformance(raw: PortfolioPerformance): PortfolioPerformance {
  return {
    ...raw,
    initial_value: parseFiniteNumber(raw.initial_value, "portfolioPerf.initial_value"),
    current_value: parseFiniteNumber(raw.current_value, "portfolioPerf.current_value"),
    total_return_pct: parseFiniteNumber(raw.total_return_pct, "portfolioPerf.total_return_pct"),
    annualized_return_pct: parseFiniteNumber(raw.annualized_return_pct, "portfolioPerf.annualized_return_pct"),
    annualized_volatility_pct: parseFiniteNumber(
      raw.annualized_volatility_pct,
      "portfolioPerf.annualized_volatility_pct"
    ),
    sharpe_ratio: parseFiniteNumber(raw.sharpe_ratio, "portfolioPerf.sharpe_ratio"),
    max_drawdown_pct: parseFiniteNumber(raw.max_drawdown_pct, "portfolioPerf.max_drawdown_pct"),
    var_95_monthly_pct: parseFiniteNumber(raw.var_95_monthly_pct, "portfolioPerf.var_95_monthly_pct"),
    var_99_monthly_pct: parseFiniteNumber(raw.var_99_monthly_pct, "portfolioPerf.var_99_monthly_pct"),
    total_transaction_costs: parseFiniteNumber(raw.total_transaction_costs, "portfolioPerf.total_transaction_costs"),
    portfolio_turnover_pct: parseFiniteNumber(raw.portfolio_turnover_pct, "portfolioPerf.portfolio_turnover_pct"),
    monthly_valuations: (raw.monthly_valuations || []).map(normalizeMonthlyValuation),
  };
}

function normalizeMarketPoint(raw: MarketPoint): MarketPoint {
  return {
    ...raw,
    month_index: parseFiniteNumber(raw.month_index, "market.month_index"),
    stress_index: parseFiniteNumber(raw.stress_index, "market.stress_index"),
    prices: normalizeNumericRecord<AssetClass>(raw.prices, "market.prices"),
    monthly_returns: normalizeNumericRecord<AssetClass>(raw.monthly_returns, "market.monthly_returns"),
    annualized_volatility: normalizeNumericRecord<AssetClass>(
      raw.annualized_volatility,
      "market.annualized_volatility"
    ),
    trend_signals: normalizeNumericRecord<AssetClass>(raw.trend_signals, "market.trend_signals"),
  };
}

function normalizeTradeRecord(raw: TradeRecord): TradeRecord {
  return {
    ...raw,
    quantity: parseFiniteNumber(raw.quantity, "trade.quantity"),
    execution_price: parseFiniteNumber(raw.execution_price, "trade.execution_price"),
    notional_amount: parseFiniteNumber(raw.notional_amount, "trade.notional_amount"),
    transaction_cost: parseFiniteNumber(raw.transaction_cost, "trade.transaction_cost"),
  };
}

function normalizeMonthlySummary(
  raw: PerformanceAnalyticsResponse["monthly_summary"][number]
): PerformanceAnalyticsResponse["monthly_summary"][number] {
  return {
    ...raw,
    month_index: parseFiniteNumber(raw.month_index, "monthly_summary.month_index"),
    stress_index: parseFiniteNumber(raw.stress_index, "monthly_summary.stress_index"),
    aggregate_aum: parseFiniteNumber(raw.aggregate_aum, "monthly_summary.aggregate_aum"),
    aggregate_return_pct: parseFiniteNumber(raw.aggregate_return_pct, "monthly_summary.aggregate_return_pct"),
    trades_proposed: parseFiniteNumber(raw.trades_proposed, "monthly_summary.trades_proposed"),
    trades_executed: parseFiniteNumber(raw.trades_executed, "monthly_summary.trades_executed"),
    trades_rejected: parseFiniteNumber(raw.trades_rejected, "monthly_summary.trades_rejected"),
    prices: normalizeNumericRecord<string>(raw.prices, "monthly_summary.prices"),
  };
}

function normalizeSimulationSummary(raw: SimulationSummary): SimulationSummary {
  return {
    ...raw,
    seed: parseFiniteNumber(raw.seed, "simulation.seed"),
    months: parseFiniteNumber(raw.months, "simulation.months"),
    client_count: parseFiniteNumber(raw.client_count, "simulation.client_count"),
    initial_aum: parseFiniteNumber(raw.initial_aum, "simulation.initial_aum"),
    final_aum: parseFiniteNumber(raw.final_aum, "simulation.final_aum"),
    aggregate_return_pct: parseFiniteNumber(raw.aggregate_return_pct, "simulation.aggregate_return_pct"),
    avg_sharpe_ratio: parseFiniteNumber(raw.avg_sharpe_ratio, "simulation.avg_sharpe_ratio"),
    worst_max_drawdown_pct: parseFiniteNumber(raw.worst_max_drawdown_pct, "simulation.worst_max_drawdown_pct"),
    total_trades_proposed: parseFiniteNumber(raw.total_trades_proposed, "simulation.total_trades_proposed"),
    total_trades_executed: parseFiniteNumber(raw.total_trades_executed, "simulation.total_trades_executed"),
    total_trades_rejected: parseFiniteNumber(raw.total_trades_rejected, "simulation.total_trades_rejected"),
    compliance_breaches_executed: parseFiniteNumber(
      raw.compliance_breaches_executed,
      "simulation.compliance_breaches_executed"
    ),
    total_transaction_costs: parseFiniteNumber(raw.total_transaction_costs, "simulation.total_transaction_costs"),
    execution_time_seconds: parseFiniteNumber(raw.execution_time_seconds, "simulation.execution_time_seconds"),
    monthly_summary: (raw.monthly_summary || []).map(normalizeMonthlySummary),
    client_results: (raw.client_results || []).map((c) => ({
      ...c,
      initial_value: parseFiniteNumber(c.initial_value, "simulation.client.initial_value"),
      final_value: parseFiniteNumber(c.final_value, "simulation.client.final_value"),
      total_return_pct: parseFiniteNumber(c.total_return_pct, "simulation.client.total_return_pct"),
      sharpe_ratio: parseFiniteNumber(c.sharpe_ratio, "simulation.client.sharpe_ratio"),
      max_drawdown_pct: parseFiniteNumber(c.max_drawdown_pct, "simulation.client.max_drawdown_pct"),
      volatility_pct: parseFiniteNumber(c.volatility_pct, "simulation.client.volatility_pct"),
      turnover_pct: parseFiniteNumber(c.turnover_pct, "simulation.client.turnover_pct"),
    })),
  };
}

function normalizeRiskAnalytics(raw: RiskAnalyticsResponse): RiskAnalyticsResponse {
  return {
    ...raw,
    stress_index: parseFiniteNumber(raw.stress_index, "risk.stress_index"),
    accounts_evaluated: parseFiniteNumber(raw.accounts_evaluated, "risk.accounts_evaluated"),
    accounts_with_risk_warnings: parseFiniteNumber(
      raw.accounts_with_risk_warnings,
      "risk.accounts_with_risk_warnings"
    ),
    avg_portfolio_volatility_pct: parseFiniteNumber(
      raw.avg_portfolio_volatility_pct,
      "risk.avg_portfolio_volatility_pct"
    ),
    avg_var_95_monthly_pct: parseFiniteNumber(raw.avg_var_95_monthly_pct, "risk.avg_var_95_monthly_pct"),
    clients: (raw.clients || []).map((c) => ({
      ...c,
      portfolio_volatility_pct: parseFiniteNumber(c.portfolio_volatility_pct, "risk.client.portfolio_volatility_pct"),
      max_volatility_ceiling_pct: parseFiniteNumber(
        c.max_volatility_ceiling_pct,
        "risk.client.max_volatility_ceiling_pct"
      ),
      var_95_monthly_pct: parseFiniteNumber(c.var_95_monthly_pct, "risk.client.var_95_monthly_pct"),
      var_99_monthly_pct: parseFiniteNumber(c.var_99_monthly_pct, "risk.client.var_99_monthly_pct"),
      current_drawdown_pct: parseFiniteNumber(c.current_drawdown_pct, "risk.client.current_drawdown_pct"),
      herfindahl_concentration: parseFiniteNumber(c.herfindahl_concentration, "risk.client.herfindahl_concentration"),
    })),
  };
}

function normalizePerformanceAnalytics(raw: PerformanceAnalyticsResponse): PerformanceAnalyticsResponse {
  return {
    ...raw,
    monthly_summary: (raw.monthly_summary || []).map(normalizeMonthlySummary),
    clients: (raw.clients || []).map((c) => ({
      ...c,
      initial_value: parseFiniteNumber(c.initial_value, "perf.client.initial_value"),
      current_value: parseFiniteNumber(c.current_value, "perf.client.current_value"),
      total_return_pct: parseFiniteNumber(c.total_return_pct, "perf.client.total_return_pct"),
      annualized_return_pct: parseFiniteNumber(c.annualized_return_pct, "perf.client.annualized_return_pct"),
      annualized_volatility_pct: parseFiniteNumber(
        c.annualized_volatility_pct,
        "perf.client.annualized_volatility_pct"
      ),
      sharpe_ratio: parseFiniteNumber(c.sharpe_ratio, "perf.client.sharpe_ratio"),
      max_drawdown_pct: parseFiniteNumber(c.max_drawdown_pct, "perf.client.max_drawdown_pct"),
      portfolio_turnover_pct: parseFiniteNumber(c.portfolio_turnover_pct, "perf.client.portfolio_turnover_pct"),
      total_transaction_costs: parseFiniteNumber(c.total_transaction_costs, "perf.client.total_transaction_costs"),
    })),
  };
}

function normalizeAgentStatus(raw: AgentStatus): AgentStatus {
  return {
    ...raw,
    invocations: parseFiniteNumber(raw.invocations, "agent.invocations"),
    successes: parseFiniteNumber(raw.successes, "agent.successes"),
    failures: parseFiniteNumber(raw.failures, "agent.failures"),
    avg_latency_ms: parseFiniteNumber(raw.avg_latency_ms, "agent.avg_latency_ms"),
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      message = err.message || err.detail || JSON.stringify(err);
    } catch {
      // keep default status error
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getOverview: async () => normalizeOverview(await request<AnalyticsOverview>("/api/analytics/overview")),
  getClients: async () => (await request<ClientProfile[]>("/api/clients")).map(normalizeClient),
  getClient: async (clientId: string) => normalizeClient(await request<ClientProfile>(`/api/clients/${clientId}`)),
  getPortfolios: async () => (await request<PortfolioSummary[]>("/api/portfolios")).map(normalizePortfolio),
  getPortfolio: async (clientId: string) =>
    normalizePortfolio(await request<PortfolioSummary>(`/api/portfolios/${clientId}`)),
  getPortfolioPerformance: async (clientId: string) =>
    normalizePortfolioPerformance(await request<PortfolioPerformance>(`/api/portfolios/${clientId}/performance`)),
  getCurrentMarket: async () => normalizeMarketPoint(await request<MarketPoint>("/api/market")),
  getMarketHistory: async () => (await request<MarketPoint[]>("/api/market/history")).map(normalizeMarketPoint),
  getTrades: async (limit = 200) =>
    (await request<TradeRecord[]>(`/api/trades?limit=${limit}`)).map(normalizeTradeRecord),
  proposeTrade: async (payload: {
    client_id: string;
    action: TradeAction;
    asset_class: AssetClass;
    quantity: number;
    tx_id?: string;
    rationale?: string;
  }) => {
    const res = await request<{
      tx_id: string;
      client_id: string;
      action: TradeAction;
      asset_class: AssetClass;
      quantity: number;
      estimated_price: number;
      estimated_notional: number;
      estimated_cost: number;
      compliance_decision: ComplianceDecision;
    }>("/api/trades/propose", { method: "POST", body: JSON.stringify(payload) });
    return {
      ...res,
      quantity: parseFiniteNumber(res.quantity, "proposal.quantity"),
      estimated_price: parseFiniteNumber(res.estimated_price, "proposal.estimated_price"),
      estimated_notional: parseFiniteNumber(res.estimated_notional, "proposal.estimated_notional"),
      estimated_cost: parseFiniteNumber(res.estimated_cost, "proposal.estimated_cost"),
    };
  },
  executeTrade: async (payload: {
    tx_id: string;
    client_id: string;
    action: TradeAction;
    asset_class: AssetClass;
    quantity: number;
    rationale?: string;
  }) => normalizeTradeRecord(await request<TradeRecord>("/api/trades/execute", { method: "POST", body: JSON.stringify(payload) })),
  validateCompliance: (payload: {
    tx_id?: string;
    client_id: string;
    action: TradeAction;
    asset_class: AssetClass;
    quantity: number;
  }) => request<ComplianceDecision>("/api/compliance/validate", { method: "POST", body: JSON.stringify(payload) }),
  getComplianceViolations: () => request<ComplianceDecision[]>("/api/compliance/violations"),
  getComplianceDecisions: () => request<ComplianceDecision[]>("/api/compliance/decisions"),
  getAuditLogs: () => request<AuditLogEntry[]>("/api/compliance/audit"),
  getRiskAnalytics: async () => normalizeRiskAnalytics(await request<RiskAnalyticsResponse>("/api/analytics/risk")),
  getPerformanceAnalytics: async () =>
    normalizePerformanceAnalytics(await request<PerformanceAnalyticsResponse>("/api/analytics/performance")),
  getAgentsStatus: async () => {
    const res = await request<{ agents: AgentStatus[]; market_regime: string; month_index: number }>(
      "/api/agents/status"
    );
    return {
      ...res,
      month_index: parseFiniteNumber(res.month_index, "agents.month_index"),
      agents: (res.agents || []).map(normalizeAgentStatus),
    };
  },
  listSimulations: async () => (await request<SimulationSummary[]>("/api/simulation")).map(normalizeSimulationSummary),
  runSimulation: async (payload: {
    seed: number;
    months: number;
    client_count: number;
    rebalance_threshold: number;
  }) =>
    normalizeSimulationSummary(
      await request<SimulationSummary>("/api/simulation/run", { method: "POST", body: JSON.stringify(payload) })
    ),
};
