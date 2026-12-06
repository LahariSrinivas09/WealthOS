import React, { useState } from "react";
import { Layout, NavTab } from "./components/Layout";
import { useWealthOS } from "./hooks/useWealthOS";
import { AgentMonitoring } from "./pages/AgentMonitoring";
import { ClientPortfolios } from "./pages/ClientPortfolios";
import { ComplianceMonitoring } from "./pages/ComplianceMonitoring";
import { ExecutiveOverview } from "./pages/ExecutiveOverview";
import { PortfolioAnalytics } from "./pages/PortfolioAnalytics";
import { SimulationCentre } from "./pages/SimulationCentre";

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const data = useWealthOS();

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      marketRegime={data.overview?.current_market_regime || data.market?.regime || "NORMAL"}
      stressIndex={data.overview?.stress_index ?? 0}
      managedAccounts={data.overview?.managed_accounts ?? data.clients.length}
      breachesExecuted={data.overview?.compliance_breaches_executed ?? 0}
      loading={data.loading}
      onRefresh={data.refresh}
    >
      {data.error && (
        <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          Backend Connection Error: {data.error}. Ensure the FastAPI backend is running on port 8000.
        </div>
      )}

      {activeTab === "overview" && (
        <ExecutiveOverview
          overview={data.overview}
          market={data.market}
          performanceAnalytics={data.performanceAnalytics}
          decisions={data.decisions}
        />
      )}

      {activeTab === "clients" && (
        <ClientPortfolios clients={data.clients} portfolios={data.portfolios} />
      )}

      {activeTab === "analytics" && (
        <PortfolioAnalytics
          portfolios={data.portfolios}
          marketHistory={data.marketHistory}
          riskAnalytics={data.riskAnalytics}
          performanceAnalytics={data.performanceAnalytics}
        />
      )}

      {activeTab === "agents" && (
        <AgentMonitoring agents={data.agents} riskAnalytics={data.riskAnalytics} />
      )}

      {activeTab === "compliance" && (
        <ComplianceMonitoring
          clients={data.clients}
          decisions={data.decisions}
          violations={data.violations}
          auditLogs={data.auditLogs}
          breachesExecuted={data.overview?.compliance_breaches_executed ?? 0}
          onRefresh={data.refresh}
        />
      )}

      {activeTab === "simulation" && (
        <SimulationCentre simulations={data.simulations} onRefresh={data.refresh} />
      )}
    </Layout>
  );
}

export default App;
