import React from "react";
import { StatusBadge } from "../components/StatusBadge";
import { AgentStatus, RiskAnalyticsResponse } from "../types/api";

interface AgentMonitoringProps {
  agents: AgentStatus[];
  riskAnalytics: RiskAnalyticsResponse | null;
}

export const AgentMonitoring: React.FC<AgentMonitoringProps> = ({ agents, riskAnalytics }) => {
  return (
    <div className="space-y-6">
      {/* 6 Agents Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {agents.map((ag) => (
          <div
            key={ag.name}
            className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4 flex flex-col justify-between space-y-3"
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-100">{ag.name}</h3>
                <StatusBadge
                  label={ag.status}
                  tone={ag.status === "HEALTHY" || ag.status === "READY" ? "green" : "red"}
                />
              </div>
              <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">{ag.responsibility}</p>
            </div>

            <div className="grid grid-cols-3 gap-2 rounded border border-slate-800 bg-[#070B14] p-2.5 text-xs tabular-nums">
              <div>
                <div className="text-[10px] text-slate-400 uppercase">Calls</div>
                <div className="font-mono font-semibold text-slate-100 mt-0.5">{ag.invocations}</div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400 uppercase">Success</div>
                <div className="font-mono font-semibold text-emerald-400 mt-0.5">{ag.successes}</div>
              </div>
              <div>
                <div className="text-[10px] text-slate-400 uppercase">Avg Latency</div>
                <div className="font-mono font-semibold text-sky-400 mt-0.5">{ag.avg_latency_ms.toFixed(2)} ms</div>
              </div>
            </div>

            <div>
              <div className="text-[11px] font-medium text-slate-300 mb-1.5">Recent Agent Telemetry</div>
              <div className="space-y-1 max-h-28 overflow-y-auto">
                {ag.recent_decisions.slice(0, 3).map((dec, idx) => (
                  <div
                    key={idx}
                    className="rounded border border-slate-800/70 bg-[#070B14] px-2 py-1 text-[10px] font-mono text-slate-400 truncate"
                  >
                    {JSON.stringify(dec)}
                  </div>
                ))}
                {ag.recent_decisions.length === 0 && (
                  <div className="text-[11px] text-slate-500">Awaiting agent invocations.</div>
                )}
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Live Risk Evaluations */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Risk Management Agent — Account Evaluations</h2>
            <p className="text-xs text-slate-400">
              Live portfolio volatility vs client ceiling, parametric VaR (95%/99%), and HHI concentration
            </p>
          </div>
          {riskAnalytics && (
            <StatusBadge
              label={`${riskAnalytics.accounts_with_risk_warnings} Risk Warnings`}
              tone={riskAnalytics.accounts_with_risk_warnings === 0 ? "green" : "amber"}
            />
          )}
        </div>
        <div className="overflow-x-auto max-h-96 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
              <tr>
                <th className="px-4 py-2.5 font-medium">Client</th>
                <th className="px-3 py-2.5 font-medium">Tier</th>
                <th className="px-3 py-2.5 font-medium text-right">Port Vol</th>
                <th className="px-3 py-2.5 font-medium text-right">Vol Ceiling</th>
                <th className="px-3 py-2.5 font-medium text-right">VaR 95% (1M)</th>
                <th className="px-3 py-2.5 font-medium text-right">VaR 99% (1M)</th>
                <th className="px-3 py-2.5 font-medium text-right">HHI</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 tabular-nums">
              {(riskAnalytics?.clients || []).map((c) => (
                <tr key={c.client_id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2 font-mono text-slate-200">{c.client_id}</td>
                  <td className="px-3 py-2 text-slate-300">{c.risk_tolerance}</td>
                  <td className="px-3 py-2 text-right font-mono text-sky-400">{c.portfolio_volatility_pct.toFixed(2)}%</td>
                  <td className="px-3 py-2 text-right font-mono text-slate-300">{c.max_volatility_ceiling_pct.toFixed(2)}%</td>
                  <td className="px-3 py-2 text-right font-mono text-amber-400">{c.var_95_monthly_pct.toFixed(2)}%</td>
                  <td className="px-3 py-2 text-right font-mono text-rose-400">{c.var_99_monthly_pct.toFixed(2)}%</td>
                  <td className="px-3 py-2 text-right font-mono text-slate-300">{c.herfindahl_concentration.toFixed(2)}</td>
                  <td className="px-4 py-2">
                    <StatusBadge label={c.within_limits ? "WITHIN LIMITS" : "WARNING"} tone={c.within_limits ? "green" : "amber"} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
