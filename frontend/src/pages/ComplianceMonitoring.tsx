import React, { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../services/api";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";
import {
  AssetClass,
  AuditLogEntry,
  ClientProfile,
  ComplianceDecision,
  TradeAction,
} from "../types/api";

interface ComplianceMonitoringProps {
  clients: ClientProfile[];
  decisions: ComplianceDecision[];
  violations: ComplianceDecision[];
  auditLogs: AuditLogEntry[];
  breachesExecuted: number;
  onRefresh: () => Promise<void>;
}

export const ComplianceMonitoring: React.FC<ComplianceMonitoringProps> = ({
  clients,
  decisions,
  violations,
  auditLogs,
  breachesExecuted,
  onRefresh,
}) => {
  const [filterMode, setFilterMode] = useState<"ALL" | "REJECTED" | "APPROVED">("ALL");
  const [clientId, setClientId] = useState(clients[0]?.client_id || "CLI-001");
  const [action, setAction] = useState<TradeAction>("BUY");
  const [assetClass, setAssetClass] = useState<AssetClass>("ALTERNATIVE");
  const [quantity, setQuantity] = useState("100");
  const [testResult, setTestResult] = useState<ComplianceDecision | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const approvedCount = decisions.filter((d) => d.status === "APPROVED").length;
  const shown = decisions.filter((d) =>
    filterMode === "ALL" ? true : d.status === filterMode
  );

  async function handleValidateOnly(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setTestError(null);
    setTestResult(null);
    try {
      const res = await api.validateCompliance({
        client_id: clientId,
        action,
        asset_class: assetClass,
        quantity: Number(quantity),
      });
      setTestResult(res);
      await onRefresh();
    } catch (err) {
      setTestError(err instanceof Error ? err.message : "Validation failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleAttemptExecute() {
    setBusy(true);
    setTestError(null);
    setTestResult(null);
    try {
      const txId = `UI-${Date.now()}`;
      await api.executeTrade({
        tx_id: txId,
        client_id: clientId,
        action,
        asset_class: assetClass,
        quantity: Number(quantity),
        rationale: "Manual Compliance Terminal Trade Execution",
      });
      await onRefresh();
    } catch (err) {
      setTestError(err instanceof Error ? err.message : "Execution rejected");
      await onRefresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard label="Total Decisions Logged" value={String(decisions.length)} accent="blue" />
        <MetricCard label="Approved Proposals" value={String(approvedCount)} accent="green" />
        <MetricCard label="Rejected Violations" value={String(violations.length)} accent="amber" />
        <MetricCard
          label="Executed Breaches"
          value={String(breachesExecuted)}
          sublabel="Mandatory invariant: must remain 0"
          accent={breachesExecuted === 0 ? "green" : "red"}
        />
      </div>

      {/* Interactive Pre-Trade Compliance Verification Terminal */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] p-4">
        <div className="flex items-center gap-2 mb-3">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-slate-100">
            Interactive Pre-Trade Compliance Gate Tester
          </h2>
        </div>
        <form onSubmit={handleValidateOnly} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Client Account</label>
            <select
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-2.5 py-1.5 text-xs text-slate-100"
            >
              {clients.map((c) => (
                <option key={c.client_id} value={c.client_id}>
                  {c.client_id} ({c.risk_tolerance})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Side</label>
            <select
              value={action}
              onChange={(e) => setAction(e.target.value as TradeAction)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Asset Class</label>
            <select
              value={assetClass}
              onChange={(e) => setAssetClass(e.target.value as AssetClass)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="EQUITY">EQUITY</option>
              <option value="FIXED_INCOME">FIXED_INCOME</option>
              <option value="ALTERNATIVE">ALTERNATIVE</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Quantity</label>
            <input
              type="number"
              min="0.01"
              step="any"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="w-full rounded border border-slate-700 bg-[#070B14] px-2.5 py-1.5 text-xs font-mono text-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            Validate Compliance
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleAttemptExecute}
            className="rounded border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 px-3 py-1.5 text-xs font-medium text-emerald-300 disabled:opacity-50"
          >
            Attempt Execution
          </button>
        </form>

        {testResult && (
          <div
            className={`mt-3 rounded border p-3 text-xs flex items-start gap-2.5 ${
              testResult.status === "APPROVED"
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
                : "border-rose-500/30 bg-rose-500/10 text-rose-200"
            }`}
          >
            {testResult.status === "APPROVED" ? (
              <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5" />
            ) : (
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
            )}
            <div>
              <div className="font-semibold">
                {testResult.status} {testResult.violation_category ? `· ${testResult.violation_category}` : ""} (
                {testResult.severity})
              </div>
              <div className="mt-0.5 opacity-90">{testResult.explanation}</div>
            </div>
          </div>
        )}
        {testError && (
          <div className="mt-3 rounded border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
            Execution Blocked: {testError}
          </div>
        )}
      </div>

      {/* Decisions Table */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-100">Compliance Decisions &amp; Violations</h2>
          <div className="flex gap-1.5">
            {(["ALL", "REJECTED", "APPROVED"] as const).map((m) => (
              <button
                key={m}
                onClick={() => setFilterMode(m)}
                className={`rounded px-2.5 py-1 text-[11px] font-medium border ${
                  filterMode === m
                    ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                    : "border-slate-800 bg-[#070B14] text-slate-400"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
        <div className="overflow-x-auto max-h-80 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
              <tr>
                <th className="px-4 py-2 font-medium">Decision ID</th>
                <th className="px-3 py-2 font-medium">Client</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Category</th>
                <th className="px-3 py-2 font-medium">Severity</th>
                <th className="px-4 py-2 font-medium">Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {shown.map((d) => (
                <tr key={d.decision_id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2 font-mono text-slate-300">{d.decision_id}</td>
                  <td className="px-3 py-2 font-mono text-slate-200">{d.client_id}</td>
                  <td className="px-3 py-2">
                    <StatusBadge label={d.status} tone={d.status === "APPROVED" ? "green" : "red"} />
                  </td>
                  <td className="px-3 py-2 font-mono text-amber-300">{d.violation_category || "—"}</td>
                  <td className="px-3 py-2 text-slate-300">{d.severity}</td>
                  <td className="px-4 py-2 text-slate-300 max-w-md">{d.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit Trail */}
      <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800">
          <h2 className="text-sm font-semibold text-slate-100">Immutable Audit Trail (Latest 50 Events)</h2>
        </div>
        <div className="overflow-x-auto max-h-64 overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-[#0A101D] border-b border-slate-800 text-slate-400 text-left">
              <tr>
                <th className="px-4 py-2 font-medium">Event</th>
                <th className="px-3 py-2 font-medium">Agent</th>
                <th className="px-3 py-2 font-medium">Client</th>
                <th className="px-3 py-2 font-medium">Outcome</th>
                <th className="px-4 py-2 font-medium">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {auditLogs.slice(0, 50).map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-2 font-mono text-slate-200">{a.event_type}</td>
                  <td className="px-3 py-2 text-sky-400">{a.agent_name}</td>
                  <td className="px-3 py-2 font-mono text-slate-300">{a.client_id || "SYSTEM"}</td>
                  <td className="px-3 py-2">
                    <StatusBadge
                      label={a.outcome}
                      tone={a.outcome === "REJECTED" ? "red" : "green"}
                    />
                  </td>
                  <td className="px-4 py-2 font-mono text-[11px] text-slate-400 max-w-lg truncate">
                    {JSON.stringify(a.details)}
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
