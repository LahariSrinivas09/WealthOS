import React, { useState } from "react";
import { Play } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../services/api";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge, regimeTone } from "../components/StatusBadge";
import { SimulationSummary } from "../types/api";

interface SimulationCentreProps {
  simulations: SimulationSummary[];
  onRefresh: () => Promise<void>;
}

function fmtUsd(val: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(val);
}

export const SimulationCentre: React.FC<SimulationCentreProps> = ({ simulations, onRefresh }) => {
  const [seed, setSeed] = useState("42");
  const [months, setMonths] = useState("24");
  const [clientCount, setClientCount] = useState("50");
  const [threshold, setThreshold] = useState("0.03");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeSim = simulations[0] || null;

  async function handleRun(e: React.FormEvent) {
    e.preventDefault();
    setRunning(true);
    setError(null);
    try {
      await api.runSimulation({
        seed: Number(seed),
        months: Number(months),
        client_count: Number(clientCount),
        rebalance_threshold: Number(threshold),
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation execution failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Control Panel */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Two-Year Multi-Regime Simulation Launcher
            </h2>
            <p className="text-xs text-slate-400">
              Runs all managed client accounts concurrently across deterministic Bull, Bear, High-Vol, and Shock regimes
            </p>
          </div>
          {running && <StatusBadge label="SIMULATION RUNNING..." tone="blue" />}
        </div>

        <form onSubmit={handleRun} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Random Seed</label>
            <input
              type="number"
              min="0"
              value={seed}
              onChange={(e) => setSeed(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-3 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Horizon (Months)</label>
            <input
              type="number"
              min="1"
              max="60"
              value={months}
              onChange={(e) => setMonths(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-3 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Client Accounts</label>
            <input
              type="number"
              min="1"
              max="100"
              value={clientCount}
              onChange={(e) => setClientCount(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-3 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Rebalance Drift Threshold</label>
            <input
              type="number"
              min="0"
              max="0.25"
              step="0.005"
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-3 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={running}
            className="inline-flex items-center justify-center gap-2 rounded bg-emerald-600 hover:bg-emerald-500 px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? "Running..." : "Run Simulation"}
          </button>
        </form>
        {error && <div className="mt-3 text-xs text-rose-400">{error}</div>}
      </div>

      {activeSim && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              label="Latest Simulation"
              value={activeSim.simulation_id}
              sublabel={`Seed ${activeSim.seed} · ${activeSim.execution_time_seconds.toFixed(2)}s runtime`}
              accent="blue"
            />
            <MetricCard
              label="Final Aggregate AUM"
              value={fmtUsd(activeSim.final_aum)}
              sublabel={`Return: ${activeSim.aggregate_return_pct >= 0 ? "+" : ""}${activeSim.aggregate_return_pct.toFixed(2)}%`}
              accent="green"
            />
            <MetricCard
              label="Avg Sharpe / Worst DD"
              value={`${activeSim.avg_sharpe_ratio.toFixed(2)} / ${activeSim.worst_max_drawdown_pct.toFixed(2)}%`}
              sublabel={`Tx Costs: ${fmtUsd(activeSim.total_transaction_costs)}`}
              accent="amber"
            />
            <MetricCard
              label="Trades Executed / Breaches"
              value={`${activeSim.total_trades_executed} / ${activeSim.compliance_breaches_executed}`}
              sublabel={`${activeSim.total_trades_rejected} Proposals Rejected`}
              accent={activeSim.compliance_breaches_executed === 0 ? "green" : "red"}
            />
          </div>

          <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
            <h3 className="text-sm font-semibold text-slate-100 mb-3">
              Monthly Aggregate Return (%) vs Market Stress
            </h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={activeSim.monthly_summary}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="month_index" stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `M${v}`} />
                  <YAxis stroke="#64748B" tick={{ fontSize: 11 }} tickFormatter={(v) => `${v}%`} />
                  <Tooltip contentStyle={{ backgroundColor: "#0A101D", borderColor: "#1E293B", fontSize: "12px" }} />
                  <Line type="monotone" dataKey="aggregate_return_pct" name="Cumulative Return %" stroke="#10B981" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800">
              <h3 className="text-sm font-semibold text-slate-100">Monthly Market &amp; Portfolio Ledger</h3>
            </div>
            <div className="overflow-x-auto max-h-80 overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
                  <tr>
                    <th className="px-4 py-2 font-medium">Month</th>
                    <th className="px-3 py-2 font-medium">Regime</th>
                    <th className="px-3 py-2 font-medium text-right">Stress</th>
                    <th className="px-3 py-2 font-medium text-right">Aggregate AUM</th>
                    <th className="px-3 py-2 font-medium text-right">Cum Return</th>
                    <th className="px-4 py-2 font-medium text-right">Executed / Rejected</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 tabular-nums">
                  {activeSim.monthly_summary.map((m) => (
                    <tr key={m.month_index}>
                      <td className="px-4 py-2 font-mono text-slate-200">M{m.month_index}</td>
                      <td className="px-3 py-2">
                        <StatusBadge label={m.regime} tone={regimeTone(m.regime)} />
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-slate-300">{(m.stress_index * 100).toFixed(1)}%</td>
                      <td className="px-3 py-2 text-right font-mono text-slate-100">{fmtUsd(m.aggregate_aum)}</td>
                      <td className={`px-3 py-2 text-right font-mono ${m.aggregate_return_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                        {m.aggregate_return_pct >= 0 ? "+" : ""}
                        {m.aggregate_return_pct.toFixed(2)}%
                      </td>
                      <td className="px-4 py-2 text-right font-mono text-slate-300">
                        {m.trades_executed} / {m.trades_rejected}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
