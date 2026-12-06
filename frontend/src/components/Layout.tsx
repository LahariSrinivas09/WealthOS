import React from "react";
import {
  Activity,
  BarChart3,
  Briefcase,
  Cpu,
  PlayCircle,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { StatusBadge, regimeTone } from "./StatusBadge";

export type NavTab =
  | "overview"
  | "clients"
  | "analytics"
  | "agents"
  | "compliance"
  | "simulation";

interface LayoutProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  marketRegime: string;
  stressIndex: number;
  managedAccounts: number;
  breachesExecuted: number;
  loading: boolean;
  onRefresh: () => void;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: React.FC<{ className?: string }> }> = [
  { id: "overview", label: "Executive Overview", icon: Activity },
  { id: "clients", label: "Client Portfolios", icon: Briefcase },
  { id: "analytics", label: "Portfolio Analytics", icon: BarChart3 },
  { id: "agents", label: "Agent Monitoring", icon: Cpu },
  { id: "compliance", label: "Compliance Gate", icon: ShieldCheck },
  { id: "simulation", label: "Simulation Centre", icon: PlayCircle },
];

export const Layout: React.FC<LayoutProps> = ({
  activeTab,
  onSelectTab,
  marketRegime,
  stressIndex,
  managedAccounts,
  breachesExecuted,
  loading,
  onRefresh,
  children,
}) => {
  return (
    <div className="min-h-screen bg-[#070B14] text-slate-100 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="w-full lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-800/90 bg-[#0A101D] flex flex-col">
        <div className="px-5 py-4 border-b border-slate-800/90">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-base font-bold tracking-tight text-slate-50 flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-sm bg-emerald-400 inline-block" />
                WealthOS
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                Autonomous Risk &amp; Portfolio Core
              </div>
            </div>
          </div>
        </div>

        <nav className="flex lg:flex-col overflow-x-auto p-2.5 gap-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors ${
                  active
                    ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                    : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/50 border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="mt-auto hidden lg:block p-4 border-t border-slate-800/90 space-y-2.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Compliance Breaches</span>
            <StatusBadge
              label={`${breachesExecuted} EXECUTED`}
              tone={breachesExecuted === 0 ? "green" : "red"}
            />
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Managed Mandates</span>
            <span className="font-mono text-slate-200">{managedAccounts}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Market Stress</span>
            <span className="font-mono text-slate-200">{(stressIndex * 100).toFixed(0)} / 100</span>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="border-b border-slate-800/90 bg-[#0A101D]/90 px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h1 className="text-sm font-semibold text-slate-100">
              {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
            </h1>
            <StatusBadge label={`REGIME: ${marketRegime}`} tone={regimeTone(marketRegime)} />
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-400 hidden sm:inline">
              Deterministic Pre-Trade Gate Active
            </span>
            <button
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800/70 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700/70 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Sync Backend
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 lg:p-6 max-w-[1600px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
};
