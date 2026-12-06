import React, { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { MetricCard } from "../components/MetricCard";
import {
  MarketPoint,
  PerformanceAnalyticsResponse,
  PortfolioSummary,
  RiskAnalyticsResponse,
} from "../types/api";

interface PortfolioAnalyticsProps {
  portfolios: PortfolioSummary[];
  marketHistory: MarketPoint[];
  riskAnalytics: RiskAnalyticsResponse | null;
  performanceAnalytics: PerformanceAnalyticsResponse | null;
}

const COLORS = ["#38BDF8", "#10B981", "#F59E0B", "#64748B"];

export const PortfolioAnalytics: React.FC<PortfolioAnalyticsProps> = ({
  portfolios,
  marketHistory,
  riskAnalytics,
  performanceAnalytics,
}) => {
  const aggregateAllocation = useMemo(() => {
    const totals = { EQUITY: 0, FIXED_INCOME: 0, ALTERNATIVE: 0, CASH: 0 };
    let grand = 0;
    portfolios.forEach((p) => {
      grand += p.total_value;
      totals.EQUITY += p.total_value * (p.allocations.EQUITY || 0);
      totals.FIXED_INCOME += p.total_value * (p.allocations.FIXED_INCOME || 0);
      totals.ALTERNATIVE += p.total_value * (p.allocations.ALTERNATIVE || 0);
      totals.CASH += p.total_value * (p.allocations.CASH || 0);
    });
    if (grand <= 0) return [];
    return [
      { name: "Equity", value: Number(((totals.EQUITY / grand) * 100).toFixed(2)) },
      { name: "Fixed Income", value: Number(((totals.FIXED_INCOME / grand) * 100).toFixed(2)) },
      { name: "Alternative", value: Number(((totals.ALTERNATIVE / grand) * 100).toFixed(2)) },
      { name: "Cash", value: Number(((totals.CASH / grand) * 100).toFixed(2)) },
    ];
  }, [portfolios]);

  const monthlyReturnsSeries = useMemo(() => {
    const ms = performanceAnalytics?.monthly_summary || [];
    return ms.map((pt, idx) => {
      const prevAum = idx > 0 ? ms[idx - 1].aggregate_aum : pt.aggregate_aum;
      const mRet = idx > 0 && prevAum > 0 ? ((pt.aggregate_aum / prevAum) - 1) * 100 : 0;
      return {
        month_index: pt.month_index,
        monthly_return_pct: Number(mRet.toFixed(3)),
        cumulative_return_pct: pt.aggregate_return_pct,
        stress_pct: Number((pt.stress_index * 100).toFixed(1)),
      };
    });
  }, [performanceAnalytics]);

  const assetPriceHistory = useMemo(
    () =>
      marketHistory.map((m) => ({
        month_index: m.month_index,
        EQUITY: m.prices.EQUITY,
        FIXED_INCOME: m.prices.FIXED_INCOME,
        ALTERNATIVE: m.prices.ALTERNATIVE,
        CASH: m.prices.CASH,
      })),
    [marketHistory]
  );

  const clientLeaderboard = useMemo(() => {
    const list = [...(performanceAnalytics?.clients || [])];
    return list.sort((a, b) => b.sharpe_ratio - a.sharpe_ratio);
  }, [performanceAnalytics]);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Avg Portfolio Volatility"
          value={riskAnalytics ? `${riskAnalytics.avg_portfolio_volatility_pct.toFixed(2)}%` : "—"}
          sublabel="Annualized across 50 mandates"
          accent="blue"
        />
        <MetricCard
          label="Avg Monthly VaR (95%)"
          value={riskAnalytics ? `${riskAnalytics.avg_var_95_monthly_pct.toFixed(2)}%` : "—"}
          sublabel="Parametric downside risk"
          accent="amber"
        />
        <MetricCard
          label="Risk Policy Warnings"
          value={riskAnalytics ? `${riskAnalytics.accounts_with_risk_warnings}` : "—"}
          sublabel={`Out of ${riskAnalytics?.accounts_evaluated ?? 0} accounts`}
          accent={riskAnalytics?.accounts_with_risk_warnings === 0 ? "green" : "amber"}
        />
        <MetricCard
          label="Top Account Sharpe"
          value={clientLeaderboard.length ? clientLeaderboard[0].sharpe_ratio.toFixed(2) : "—"}
          sublabel={clientLeaderboard.length ? `${clientLeaderboard[0].client_id} (${clientLeaderboard[0].risk_tolerance})` : undefined}
          accent="green"
        />
      </div>

      {/* Allocation & Market Price Curves */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <h2 className="text-sm font-semibold text-slate-100 mb-1">Aggregate Asset Allocation</h2>
          <p className="text-xs text-slate-400 mb-3">AUM-weighted distribution across 4 asset classes</p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={aggregateAllocation}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={55}
                  outerRadius={88}
                  paddingAngle={2}
                >
                  {aggregateAllocation.map((_, idx) => (
                    <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ backgroundColor: "#0A101D", borderColor: "#1E293B", fontSize: "12px" }}
                  formatter={(v: number) => [`${v}%`, "Weight"]}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="xl:col-span-2 rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
          <h2 className="text-sm font-semibold text-slate-100 mb-1">Simulated Asset Index Performance</h2>
          <p className="text-xs text-slate-400 mb-3">Normalized base 100 across Equity, Fixed Income, Alternative, and Cash</p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={assetPriceHistory}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="month_index" stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `M${v}`} />
                <YAxis stroke="#64748B" tick={{ fontSize: 11 }} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ backgroundColor: "#0A101D", borderColor: "#1E293B", fontSize: "12px" }} />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Line type="monotone" dataKey="EQUITY" stroke="#38BDF8" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="FIXED_INCOME" stroke="#10B981" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="ALTERNATIVE" stroke="#F59E0B" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="CASH" stroke="#94A3B8" strokeWidth={1.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Monthly Returns vs Stress */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
        <h2 className="text-sm font-semibold text-slate-100 mb-1">Aggregate Monthly Returns (%)</h2>
        <p className="text-xs text-slate-400 mb-3">Month-over-month return across the 24-month multi-regime timeline</p>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={monthlyReturnsSeries}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
              <XAxis dataKey="month_index" stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `M${v}`} />
              <YAxis stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `${v}%`} />
              <Tooltip contentStyle={{ backgroundColor: "#0A101D", borderColor: "#1E293B", fontSize: "12px" }} />
              <Bar dataKey="monthly_return_pct" name="Monthly Return %">
                {monthlyReturnsSeries.map((entry, idx) => (
                  <Cell key={idx} fill={entry.monthly_return_pct >= 0 ? "#10B981" : "#F43F5E"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Risk & Performance Comparison Table */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800">
          <h2 className="text-sm font-semibold text-slate-100">Portfolio Performance &amp; Risk Comparison</h2>
        </div>
        <div className="overflow-x-auto max-h-96 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Client</th>
                <th className="px-3 py-2.5 font-medium">Risk Tier</th>
                <th className="px-3 py-2.5 font-medium text-right">Total Return</th>
                <th className="px-3 py-2.5 font-medium text-right">Ann. Vol</th>
                <th className="px-3 py-2.5 font-medium text-right">Sharpe</th>
                <th className="px-3 py-2.5 font-medium text-right">Max Drawdown</th>
                <th className="px-4 py-2.5 font-medium text-right">Turnover</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 tabular-nums">
              {clientLeaderboard.map((c) => (
                <tr key={c.client_id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2 font-mono text-slate-200">{c.client_id}</td>
                  <td className="px-3 py-2 text-slate-300">{c.risk_tolerance}</td>
                  <td className={`px-3 py-2 text-right font-mono ${c.total_return_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {c.total_return_pct >= 0 ? "+" : ""}
                    {c.total_return_pct.toFixed(2)}%
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-slate-300">{c.annualized_volatility_pct.toFixed(2)}%</td>
                  <td className="px-3 py-2 text-right font-mono text-sky-400">{c.sharpe_ratio.toFixed(2)}</td>
                  <td className="px-3 py-2 text-right font-mono text-amber-400">{c.max_drawdown_pct.toFixed(2)}%</td>
                  <td className="px-4 py-2 text-right font-mono text-slate-400">{c.portfolio_turnover_pct.toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
