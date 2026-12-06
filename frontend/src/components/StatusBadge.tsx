import React from "react";

interface StatusBadgeProps {
  label: string;
  tone?: "green" | "blue" | "amber" | "red" | "slate";
}

const TONE_MAP: Record<NonNullable<StatusBadgeProps["tone"]>, string> = {
  green: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  blue: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  amber: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  red: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  slate: "border-slate-700 bg-slate-800/70 text-slate-300",
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({ label, tone = "slate" }) => (
  <span
    className={`inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium tracking-wide ${TONE_MAP[tone]}`}
  >
    {label}
  </span>
);

export function regimeTone(regime: string): NonNullable<StatusBadgeProps["tone"]> {
  switch (regime) {
    case "BULL":
      return "green";
    case "NORMAL":
      return "blue";
    case "BEAR":
      return "amber";
    case "HIGH_VOLATILITY":
    case "SHOCK":
      return "red";
    default:
      return "slate";
  }
}

export function riskTone(risk: string): NonNullable<StatusBadgeProps["tone"]> {
  switch (risk) {
    case "CONSERVATIVE":
      return "blue";
    case "MODERATE":
    case "BALANCED":
      return "slate";
    case "GROWTH":
      return "green";
    case "AGGRESSIVE":
      return "amber";
    default:
      return "slate";
  }
}
