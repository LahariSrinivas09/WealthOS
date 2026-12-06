import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import {
  AgentStatus,
  AnalyticsOverview,
  AuditLogEntry,
  ClientProfile,
  ComplianceDecision,
  MarketPoint,
  PerformanceAnalyticsResponse,
  PortfolioSummary,
  RiskAnalyticsResponse,
  SimulationSummary,
  TradeRecord,
} from "../types/api";

export interface WealthOSDataState {
  overview: AnalyticsOverview | null;
  clients: ClientProfile[];
  portfolios: PortfolioSummary[];
  market: MarketPoint | null;
  marketHistory: MarketPoint[];
  trades: TradeRecord[];
  decisions: ComplianceDecision[];
  violations: ComplianceDecision[];
  auditLogs: AuditLogEntry[];
  riskAnalytics: RiskAnalyticsResponse | null;
  performanceAnalytics: PerformanceAnalyticsResponse | null;
  agents: AgentStatus[];
  simulations: SimulationSummary[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function useWealthOS(): WealthOSDataState {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [clients, setClients] = useState<ClientProfile[]>([]);
  const [portfolios, setPortfolios] = useState<PortfolioSummary[]>([]);
  const [market, setMarket] = useState<MarketPoint | null>(null);
  const [marketHistory, setMarketHistory] = useState<MarketPoint[]>([]);
  const [trades, setTrades] = useState<TradeRecord[]>([]);
  const [decisions, setDecisions] = useState<ComplianceDecision[]>([]);
  const [violations, setViolations] = useState<ComplianceDecision[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [riskAnalytics, setRiskAnalytics] = useState<RiskAnalyticsResponse | null>(null);
  const [performanceAnalytics, setPerformanceAnalytics] = useState<PerformanceAnalyticsResponse | null>(null);
  const [agents, setAgents] = useState<AgentStatus[]>([]);
  const [simulations, setSimulations] = useState<SimulationSummary[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [
        ov,
        cl,
        pf,
        mk,
        mkHist,
        tr,
        dec,
        viol,
        aud,
        rk,
        perf,
        ag,
        sims,
      ] = await Promise.all([
        api.getOverview(),
        api.getClients(),
        api.getPortfolios(),
        api.getCurrentMarket(),
        api.getMarketHistory(),
        api.getTrades(200),
        api.getComplianceDecisions(),
        api.getComplianceViolations(),
        api.getAuditLogs(),
        api.getRiskAnalytics(),
        api.getPerformanceAnalytics(),
        api.getAgentsStatus(),
        api.listSimulations(),
      ]);

      setOverview(ov);
      setClients(cl);
      setPortfolios(pf);
      setMarket(mk);
      setMarketHistory(mkHist);
      setTrades(tr);
      setDecisions(dec);
      setViolations(viol);
      setAuditLogs(aud);
      setRiskAnalytics(rk);
      setPerformanceAnalytics(perf);
      setAgents(ag.agents);
      setSimulations(sims);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load WealthOS backend state");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return {
    overview,
    clients,
    portfolios,
    market,
    marketHistory,
    trades,
    decisions,
    violations,
    auditLogs,
    riskAnalytics,
    performanceAnalytics,
    agents,
    simulations,
    loading,
    error,
    refresh,
  };
}
