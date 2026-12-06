import React from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  BarChart,
  Bar,
} from "recharts";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge, regimeTone } from "../components/StatusBadge";
import {
  AnalyticsOverview,
  ComplianceDecision,
  MarketPoint,
  PerformanceAnalyticsResponse,
} from "../types/api";

interface ExecutiveOverviewProps {
  overview: AnalyticsOverview | null;
  market: MarketPoint | null;
  performanceAnalytics: PerformanceAnalyticsResponse | null;
  decisions: ComplianceDecision[];
}

function fmtUsd(val: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(val);
}

export const ExecutiveOverview: React.FC<ExecutiveOverviewProps> = ({
  overview,
  market,
  performanceAnalytics,
  decisions,
}) => {
  const monthly = performanceAnalytics?.monthly_summary || [];

  return (
    <div className="space-y-6">
      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard
          label="Total Assets Under Management"
          value={overview ? fmtUsd(overview.total_aum) : "—"}
          sublabel={
            overview ? `Initial Capital: ${fmtUsd(overview.initial_aum)}` : undefined
          }
          accent="blue"
        />
        <MetricCard
          label="Aggregate Portfolio Return"
          value={
            overview
              ? `${overview.overall_return_pct >= 0 ? "+" : ""}${overview.overall_return_pct.toFixed(2)}%`
              : "—"
          }
          sublabel={`${overview?.managed_accounts ?? 0} Isolated Client Accounts`}
          accent={overview && overview.overall_return_pct >= 0 ? "green" : "red"}
        />
        <MetricCard
          label="Transactions & Compliance"
          value={overview ? `${overview.executed_transactions.toLocaleString()}` : "—"}
          sublabel={
            overview
              ? `${overview.compliance_violations_count} Rejected · ${overview.compliance_breaches_executed} Breaches Executed`
              : undefined
          }
          accent={overview?.compliance_breaches_executed === 0 ? "green" : "red"}
        />
        <MetricCard
          label="Market Condition & Stress"
          value={overview ? overview.current_market_regime : "—"}
          sublabel={
            overview
              ? `Month ${overview.current_month_index} · Stress Index ${(overview.stress_index * 100).toFixed(1)}%`
              : undefined
          }
          accent={
            overview?.current_market_regime === "BULL"
              ? "green"
              : overview?.current_market_regime === "SHOCK" ||
                overview?.current_market_regime === "HIGH_VOLATILITY"
              ? "amber"
              : "blue"
          }
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2 rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Aggregate AUM Trajectory (24-Month Horizon)
              </h2>
              <p className="text-xs text-slate-400">
                Total managed value across all 50 accounts computed from persisted monthly snapshots
              </p>
            </div>
            {market && (
              <StatusBadge label={`M${market.month_index} · ${market.regime}`} tone={regimeTone(market.regime)} />
            )}
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthly}>
                <defs>
                  <linearGradient id="aumGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10B981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10B981" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis
                  dataKey="month_index"
                  stroke="#64748B"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(v) => `M${v}`}
                />
                <YAxis
                  stroke="#64748B"
                  tick={{ fontSize: 11 }}
                  domain={["auto", "auto"]}
                  tickFormatter={(v) => `$${(v / 1_000_000).toFixed(1)}M`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0A101D",
                    borderColor: "#1E293B",
                    fontSize: "12px",
                  }}
                  formatter={(value: number) => [fmtUsd(value), "Aggregate AUM"]}
                  labelFormatter={(l) => `Month ${l}`}
                />
                <Area
                  type="monotone"
                  dataKey="aggregate_aum"
                  stroke="#10B981"
                  strokeWidth={2}
                  fill="url(#aumGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-slate-100">Monthly Rebalance Activity</h2>
            <p className="text-xs text-slate-400">Executed vs compliance-rejected trades per month</p>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthly}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="month_index" stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `M${v}`} />
                <YAxis stroke="#64748B" tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0A101D",
                    borderColor: "#1E293B",
                    fontSize: "12px",
                  }}
                />
                <Bar dataKey="trades_executed" name="Executed" fill="#38BDF8" radius={[2, 2, 0, 0]} />
                <Bar dataKey="trades_rejected" name="Rejected" fill="#F43F5E" radius={[2, 2, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Market Snapshot + Recent Compliance Decisions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <h2 className="text-sm font-semibold text-slate-100 mb-3">
            Asset Class Market Intelligence (Current Month)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 text-left">
                  <th className="py-2 font-medium">Asset Class</th>
                  <th className="py-2 font-medium text-right">Index Price</th>
                  <th className="py-2 font-medium text-right">Monthly Ret</th>
                  <th className="py-2 font-medium text-right">Ann. Vol</th>
                  <th className="py-2 font-medium text-right">3M Trend</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 tabular-nums">
                {market &&
                  (["EQUITY", "FIXED_INCOME", "ALTERNATIVE", "CASH"] as const).map((asset) => (
                    <tr key={asset}>
                      <td className="py-2.5 font-medium text-slate-200">{asset}</td>
                      <td className="py-2.5 text-right font-mono">${market.prices[asset]?.toFixed(2)}</td>
                      <td
                        className={`py-2.5 text-right font-mono ${
                          (market.monthly_returns[asset] ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {(market.monthly_returns[asset] ?? 0) >= 0 ? "+" : ""}
                        {market.monthly_returns[asset]?.toFixed(2)}%
                      </td>
                      <td className="py-2.5 text-right font-mono text-slate-300">
                        {market.annualized_volatility[asset]?.toFixed(2)}%
                      </td>
                      <td
                        className={`py-2.5 text-right font-mono ${
                          (market.trend_signals[asset] ?? 0) >= 0 ? "text-sky-400" : "text-amber-400"
                        }`}
                      >
                        {(market.trend_signals[asset] ?? 0) >= 0 ? "+" : ""}
                        {market.trend_signals[asset]?.toFixed(2)}%
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <h2 className="text-sm font-semibold text-slate-100 mb-3">
            Latest Compliance Gate Decisions
          </h2>
          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {decisions.slice(0, 8).map((d) => (
              <div
                key={d.decision_id}
                className="flex items-start justify-between gap-3 rounded border border-slate-800/80 bg-[#0A101D] px-3 py-2 text-xs"
              >
                <div className="min-w-0">
                  <div className="font-mono text-slate-200 truncate">
                    {d.client_id} · {d.tx_id}
                  </div>
                  <div className="text-slate-400 mt-0.5 line-clamp-1">{d.explanation}</div>
                </div>
                <StatusBadge label={d.status} tone={d.status === "APPROVED" ? "green" : "red"} />
              </div>
            ))}
            {decisions.length === 0 && (
              <div className="text-xs text-slate-500 py-4 text-center">No compliance decisions recorded yet.</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
