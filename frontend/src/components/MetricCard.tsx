import React from "react";

interface MetricCardProps {
  label: string;
  value: string;
  sublabel?: string;
  accent?: "default" | "green" | "blue" | "amber" | "red";
}

const ACCENT_MAP: Record<NonNullable<MetricCardProps["accent"]>, string> = {
  default: "text-slate-100",
  green: "text-emerald-400",
  blue: "text-sky-400",
  amber: "text-amber-400",
  red: "text-rose-400",
};

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  sublabel,
  accent = "default",
}) => {
  return (
    <div className="rounded-lg border border-slate-800/90 bg-[#0D1424] px-4 py-3.5">
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
        {label}
      </div>
      <div className={`mt-1.5 text-2xl font-semibold tracking-tight tabular-nums ${ACCENT_MAP[accent]}`}>
        {value}
      </div>
      {sublabel && (
        <div className="mt-1 text-xs text-slate-400 tabular-nums">{sublabel}</div>
      )}
    </div>
  );
};
