"use client";
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { SNAPSHOT } from "@/lib/api";

export function Panel({ title, subtitle, right, children, className = "", bodyClass = "" }: {
  title?: ReactNode; subtitle?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <motion.section
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
      className={`glow-panel rounded-xl flex flex-col min-w-0 ${className}`}
    >
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 px-4 pt-3 pb-2 border-b border-white/5">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold tracking-[0.18em] uppercase text-zinc-200 truncate">{title}</div>
            {subtitle && <div className="text-[11px] text-zinc-500 truncate">{subtitle}</div>}
          </div>
          {right}
        </header>
      )}
      <div className={`p-4 min-h-0 flex-1 ${bodyClass}`}>{children}</div>
    </motion.section>
  );
}

export function Stat({ label, value, sub, valueClass = "" }: { label: string; value: ReactNode; sub?: ReactNode; valueClass?: string }) {
  return (
    <div className="min-w-0">
      <div className="label">{label}</div>
      <div className={`num text-lg font-semibold leading-tight mt-0.5 truncate ${valueClass}`}>{value}</div>
      {sub && <div className="text-[11px] text-zinc-500 truncate">{sub}</div>}
    </div>
  );
}

/** Every data panel states where its numbers come from. */
export function Provenance({ kind, detail }: { kind?: string | null; detail?: ReactNode }) {
  const k = (kind || "UNKNOWN").toUpperCase();
  const cls = k === "HISTORICAL" ? "border-volt/40 text-volt bg-volt/5"
    : k === "SYNTHETIC" ? "border-amber/50 text-amber bg-amber/10"
    : k === "PAPER" ? "border-neon/50 text-neon bg-neon/10"
    : k === "LIVE PUBLIC DATA" ? (SNAPSHOT ? "border-amber/50 text-amber bg-amber/10" : "border-profit/40 text-profit bg-profit/5")
    : "border-zinc-600 text-zinc-400";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[10px] tracking-widest uppercase ${cls}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {k === "HISTORICAL" ? "Historical backtest data" : k === "SYNTHETIC" ? "Synthetic fixture" : k === "PAPER" ? "Paper trading · simulated fills" : SNAPSHOT && k === "LIVE PUBLIC DATA" ? "Live public data · frozen at snapshot time" : k}
      {detail && <span className="normal-case tracking-normal text-zinc-400">· {detail}</span>}
    </span>
  );
}

export function Badge({ children, color = "neon" }: { children: ReactNode; color?: "neon" | "profit" | "loss" | "amber" | "volt" | "zinc" }) {
  const map: Record<string, string> = {
    neon: "border-neon/50 text-neon bg-neon/10", profit: "border-profit/50 text-profit bg-profit/10",
    loss: "border-loss/50 text-loss bg-loss/10", amber: "border-amber/50 text-amber bg-amber/10",
    volt: "border-volt/50 text-volt bg-volt/10", zinc: "border-zinc-600 text-zinc-400 bg-zinc-800/40",
  };
  return <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold tracking-wider uppercase ${map[color]}`}>{children}</span>;
}

export function ClassBadge({ cls }: { cls?: string | null }) {
  if (!cls) return <Badge color="zinc">n/a</Badge>;
  return <Badge color={cls === "MATCH" ? "profit" : cls === "SPLIT" ? "amber" : cls === "NOVEL" ? "volt" : "zinc"}>{cls}</Badge>;
}

export function StatusDot({ status }: { status: string }) {
  const c = status === "OPERATIONAL" ? "bg-profit shadow-[0_0_8px_#10b981]" : status === "PARTIAL" ? "bg-amber shadow-[0_0_8px_#f59e0b]" : "bg-zinc-600";
  return <span className={`inline-block h-2 w-2 rounded-full ${c}`} />;
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-md border border-loss/40 bg-loss/10 px-3 py-2 text-xs text-loss">{error}</div>;
}

export function Button({ children, onClick, disabled, variant = "primary", className = "" }: {
  children: ReactNode; onClick?: () => void; disabled?: boolean; variant?: "primary" | "ghost" | "danger"; className?: string;
}) {
  const v = variant === "primary"
    ? "bg-gradient-to-r from-neon to-magenta text-white shadow-[0_0_18px_-4px_#a855f7] hover:brightness-110"
    : variant === "danger" ? "bg-loss/90 text-white hover:bg-loss shadow-[0_0_18px_-4px_#f43f5e]"
    : "border border-edge text-zinc-300 hover:border-neon/60 hover:text-white";
  return (
    <button onClick={onClick} disabled={disabled}
      className={`rounded-md px-3 py-1.5 text-xs font-semibold tracking-wide transition disabled:opacity-40 disabled:cursor-not-allowed ${v} ${className}`}>
      {children}
    </button>
  );
}

export function Spark({ values, width = 110, height = 28 }: { values: number[]; width?: number; height?: number }) {
  if (!values?.length) return null;
  const min = Math.min(...values), max = Math.max(...values);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * width},${height - ((v - min) / (max - min || 1)) * height}`).join(" ");
  const up = values[values.length - 1] >= values[0];
  return (
    <svg width={width} height={height} className="overflow-visible">
      <polyline points={pts} fill="none" stroke={up ? "#10b981" : "#f43f5e"} strokeWidth="1.4" />
    </svg>
  );
}
