import React, { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Search, X } from "lucide-react";
import { api } from "../services/api";
import { ClientProfile, PortfolioPerformance, PortfolioSummary } from "../types/api";
import { StatusBadge, riskTone } from "../components/StatusBadge";

interface ClientPortfoliosProps {
  clients: ClientProfile[];
  portfolios: PortfolioSummary[];
}

function fmtUsd(val: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(val);
}

export const ClientPortfolios: React.FC<ClientPortfoliosProps> = ({ clients, portfolios }) => {
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState<string>("ALL");
  const [selectedClientId, setSelectedClientId] = useState<string | null>(null);
  const [detailPerf, setDetailPerf] = useState<PortfolioPerformance | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const clientMap = useMemo(() => {
    const m = new Map<string, ClientProfile>();
    clients.forEach((c) => m.set(c.client_id, c));
    return m;
  }, [clients]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return portfolios.filter((p) => {
      if (riskFilter !== "ALL" && p.risk_tolerance !== riskFilter) return false;
      if (!q) return true;
      return (
        p.client_id.toLowerCase().includes(q) ||
        p.client_name.toLowerCase().includes(q) ||
        p.investment_objective.toLowerCase().includes(q)
      );
    });
  }, [portfolios, search, riskFilter]);

  const selectedPortfolio = useMemo(
    () => portfolios.find((p) => p.client_id === selectedClientId) || null,
    [portfolios, selectedClientId]
  );
  const selectedClient = selectedClientId ? clientMap.get(selectedClientId) || null : null;

  useEffect(() => {
    if (!selectedClientId) {
      setDetailPerf(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    api
      .getPortfolioPerformance(selectedClientId)
      .then((res) => {
        if (!cancelled) setDetailPerf(res);
      })
      .catch(() => {
        if (!cancelled) setDetailPerf(null);
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedClientId]);

  return (
    <div className="space-y-5">
      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800/90 bg-[#0D1424] px-4 py-3">
        <div className="relative flex-1 min-w-[220px] max-w-md">
          <Search className="h-4 w-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by client ID, name, or objective..."
            className="w-full rounded-md border border-slate-700/80 bg-[#070B14] pl-9 pr-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {(["ALL", "CONSERVATIVE", "MODERATE", "BALANCED", "GROWTH", "AGGRESSIVE"] as const).map((tier) => (
            <button
              key={tier}
              onClick={() => setRiskFilter(tier)}
              className={`rounded px-2.5 py-1 text-[11px] font-medium border ${
                riskFilter === tier
                  ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                  : "border-slate-800 bg-[#070B14] text-slate-400 hover:text-slate-200"
              }`}
            >
              {tier}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5 items-start">
        {/* Accounts Table */}
        <div className={`${selectedPortfolio ? "xl:col-span-2" : "xl:col-span-3"} rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden`}>
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">
              Client Accounts ({filtered.length} of {portfolios.length})
            </h2>
            <span className="text-xs text-slate-400">Click any row to inspect mandate &amp; holdings</span>
          </div>
          <div className="overflow-x-auto max-h-[620px] overflow-y-auto">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Client</th>
                  <th className="px-3 py-2.5 font-medium">Risk Tier</th>
                  <th className="px-3 py-2.5 font-medium">Objective</th>
                  <th className="px-3 py-2.5 font-medium text-right">Portfolio Value</th>
                  <th className="px-3 py-2.5 font-medium text-right">Return</th>
                  <th className="px-4 py-2.5 font-medium">Allocation (EQ / FI / ALT / CASH)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 tabular-nums">
                {filtered.map((p) => {
                  const eq = (p.allocations.EQUITY || 0) * 100;
                  const fi = (p.allocations.FIXED_INCOME || 0) * 100;
                  const alt = (p.allocations.ALTERNATIVE || 0) * 100;
                  const cash = (p.allocations.CASH || 0) * 100;
                  const selected = p.client_id === selectedClientId;

                  return (
                    <tr
                      key={p.client_id}
                      onClick={() => setSelectedClientId(p.client_id)}
                      className={`cursor-pointer transition-colors ${
                        selected ? "bg-sky-500/10" : "hover:bg-slate-800/40"
                      }`}
                    >
                      <td className="px-4 py-2.5">
                        <div className="font-mono font-medium text-slate-100">{p.client_id}</div>
                        <div className="text-[11px] text-slate-400 truncate max-w-[170px]">{p.client_name}</div>
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusBadge label={p.risk_tolerance} tone={riskTone(p.risk_tolerance)} />
                      </td>
                      <td className="px-3 py-2.5 text-slate-300 text-[11px]">{p.investment_objective}</td>
                      <td className="px-3 py-2.5 text-right font-mono text-slate-100">{fmtUsd(p.total_value)}</td>
                      <td
                        className={`px-3 py-2.5 text-right font-mono font-medium ${
                          p.cumulative_return_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {p.cumulative_return_pct >= 0 ? "+" : ""}
                        {p.cumulative_return_pct.toFixed(2)}%
                      </td>
                      <td className="px-4 py-2.5 min-w-[200px]">
                        <div className="h-2 w-full rounded-full overflow-hidden bg-slate-800 flex">
                          <div style={{ width: `${eq}%` }} className="bg-sky-400" title={`EQ ${eq.toFixed(1)}%`} />
                          <div style={{ width: `${fi}%` }} className="bg-emerald-400" title={`FI ${fi.toFixed(1)}%`} />
                          <div style={{ width: `${alt}%` }} className="bg-amber-400" title={`ALT ${alt.toFixed(1)}%`} />
                          <div style={{ width: `${cash}%` }} className="bg-slate-500" title={`CASH ${cash.toFixed(1)}%`} />
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono mt-1">
                          {eq.toFixed(0)} / {fi.toFixed(0)} / {alt.toFixed(0)} / {cash.toFixed(0)}%
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Client Inspection Panel */}
        {selectedPortfolio && (
          <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4 space-y-4">
            <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <div className="text-xs font-mono text-sky-400">{selectedPortfolio.client_id}</div>
                <h3 className="text-sm font-semibold text-slate-100">{selectedPortfolio.client_name}</h3>
                <div className="text-[11px] text-slate-400 mt-0.5">
                  {selectedPortfolio.risk_tolerance} · {selectedPortfolio.investment_objective}
                </div>
              </div>
              <button
                onClick={() => setSelectedClientId(null)}
                className="text-slate-400 hover:text-slate-200 p-1"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-2.5 text-xs tabular-nums">
              <div className="rounded border border-slate-800 bg-[#070B14] p-2.5">
                <div className="text-slate-400 text-[11px]">Total Value</div>
                <div className="font-mono font-semibold text-slate-100 mt-0.5">
                  {fmtUsd(selectedPortfolio.total_value)}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#070B14] p-2.5">
                <div className="text-slate-400 text-[11px]">Cash Reserve</div>
                <div className="font-mono font-semibold text-slate-100 mt-0.5">
                  {fmtUsd(selectedPortfolio.cash_balance)}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#070B14] p-2.5">
                <div className="text-slate-400 text-[11px]">Sharpe / Max DD</div>
                <div className="font-mono font-semibold text-emerald-400 mt-0.5">
                  {detailPerf ? `${detailPerf.sharpe_ratio.toFixed(2)} / ${detailPerf.max_drawdown_pct.toFixed(2)}%` : "—"}
                </div>
              </div>
              <div className="rounded border border-slate-800 bg-[#070B14] p-2.5">
                <div className="text-slate-400 text-[11px]">Tx Costs / Turnover</div>
                <div className="font-mono font-semibold text-slate-200 mt-0.5">
                  {detailPerf
                    ? `${fmtUsd(detailPerf.total_transaction_costs)} / ${detailPerf.portfolio_turnover_pct.toFixed(1)}%`
                    : "—"}
                </div>
              </div>
            </div>

            {selectedClient && (
              <div className="rounded border border-slate-800 bg-[#070B14] p-3 text-[11px] space-y-1">
                <div className="font-semibold text-slate-300">Mandate Policy Constraints</div>
                <div className="text-slate-400 font-mono">
                  Max EQ {(selectedClient.max_equity_pct * 100).toFixed(0)}% · Max FI{" "}
                  {(selectedClient.max_fixed_income_pct * 100).toFixed(0)}% · Max ALT{" "}
                  {(selectedClient.max_alternative_pct * 100).toFixed(0)}% · Min Cash{" "}
                  {(selectedClient.liquidity_requirement_pct * 100).toFixed(0)}%
                </div>
                <div className="text-slate-400 font-mono">
                  Vol Ceiling {(selectedClient.max_volatility_ceiling * 100).toFixed(1)}% · Restricted:{" "}
                  {selectedClient.restricted_assets.length > 0
                    ? selectedClient.restricted_assets.join(", ")
                    : "None"}
                </div>
              </div>
            )}

            {/* Holdings */}
            <div>
              <div className="text-xs font-semibold text-slate-300 mb-2">Asset Holdings</div>
              <div className="space-y-1.5 text-xs tabular-nums">
                {selectedPortfolio.holdings.map((h) => (
                  <div
                    key={h.asset_class}
                    className="flex items-center justify-between rounded border border-slate-800/80 bg-[#070B14] px-2.5 py-1.5"
                  >
                    <div>
                      <div className="font-medium text-slate-200">{h.asset_class}</div>
                      <div className="text-[10px] font-mono text-slate-400">
                        {h.quantity.toFixed(2)} units @ avg ${h.average_cost.toFixed(2)}
                      </div>
                    </div>
                    <div className="text-right font-mono">
                      <div className="text-slate-100">{fmtUsd(h.market_value)}</div>
                      <div className={h.unrealized_pnl >= 0 ? "text-emerald-400 text-[10px]" : "text-rose-400 text-[10px]"}>
                        {h.unrealized_pnl >= 0 ? "+" : ""}
                        {fmtUsd(h.unrealized_pnl)}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Client Valuation Curve */}
            <div>
              <div className="text-xs font-semibold text-slate-300 mb-2">
                Historical Valuation {detailLoading ? "(Loading...)" : ""}
              </div>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={detailPerf?.monthly_valuations || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis dataKey="month_index" stroke="#64748B" tick={{ fontSize: 10 }} tickFormatter={(v) => `M${v}`} />
                    <YAxis
                      stroke="#64748B"
                      tick={{ fontSize: 10 }}
                      domain={["auto", "auto"]}
                      tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`}
                    />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0A101D", borderColor: "#1E293B", fontSize: "11px" }}
                      formatter={(val: number) => [fmtUsd(val), "Value"]}
                    />
                    <Area type="monotone" dataKey="total_value" stroke="#38BDF8" fill="#38BDF8" fillOpacity={0.18} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
