import {
  AgentStatus,
  AnalyticsOverview,
  AuditLogEntry,
  ClientProfile,
  ComplianceDecision,
  MarketPoint,
  PerformanceAnalyticsResponse,
  PortfolioPerformance,
  PortfolioSummary,
  RiskAnalyticsResponse,
  SimulationSummary,
  TradeAction,
  TradeRecord,
  AssetClass,
} from "../types/api";

const BASE = import.meta.env.VITE_API_BASE_URL || "";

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
  getOverview: () => request<AnalyticsOverview>("/api/analytics/overview"),
  getClients: () => request<ClientProfile[]>("/api/clients"),
  getClient: (clientId: string) => request<ClientProfile>(`/api/clients/${clientId}`),
  getPortfolios: () => request<PortfolioSummary[]>("/api/portfolios"),
  getPortfolio: (clientId: string) => request<PortfolioSummary>(`/api/portfolios/${clientId}`),
  getPortfolioPerformance: (clientId: string) =>
    request<PortfolioPerformance>(`/api/portfolios/${clientId}/performance`),
  getCurrentMarket: () => request<MarketPoint>("/api/market"),
  getMarketHistory: () => request<MarketPoint[]>("/api/market/history"),
  getTrades: (limit = 200) => request<TradeRecord[]>(`/api/trades?limit=${limit}`),
  proposeTrade: (payload: {
    client_id: string;
    action: TradeAction;
    asset_class: AssetClass;
    quantity: number;
    tx_id?: string;
    rationale?: string;
  }) =>
    request<{
      tx_id: string;
      estimated_price: number;
      estimated_notional: number;
      estimated_cost: number;
      compliance_decision: ComplianceDecision;
    }>("/api/trades/propose", { method: "POST", body: JSON.stringify(payload) }),
  executeTrade: (payload: {
    tx_id: string;
    client_id: string;
    action: TradeAction;
    asset_class: AssetClass;
    quantity: number;
    rationale?: string;
  }) => request<TradeRecord>("/api/trades/execute", { method: "POST", body: JSON.stringify(payload) }),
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
  getRiskAnalytics: () => request<RiskAnalyticsResponse>("/api/analytics/risk"),
  getPerformanceAnalytics: () => request<PerformanceAnalyticsResponse>("/api/analytics/performance"),
  getAgentsStatus: () =>
    request<{ agents: AgentStatus[]; market_regime: string; month_index: number }>("/api/agents/status"),
  listSimulations: () => request<SimulationSummary[]>("/api/simulation"),
  runSimulation: (payload: {
    seed: number;
    months: number;
    client_count: number;
    rebalance_threshold: number;
  }) => request<SimulationSummary>("/api/simulation/run", { method: "POST", body: JSON.stringify(payload) }),
};
