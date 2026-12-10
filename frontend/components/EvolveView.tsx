"use client";
import { useState } from "react";
import { fmt, tone, useApi, type Json } from "@/lib/api";
import { Badge, ErrorNote, Panel, Stat } from "./ui";

const VERDICT: Record<string, "profit" | "loss" | "amber" | "zinc" | "volt"> = {
  VALIDATED: "profit", PENDING_FORWARD: "volt", CANDIDATE: "volt", NO_CANDIDATE: "zinc", SCREEN_FAILED: "loss",
  FORWARD_FAILED: "loss", INCONCLUSIVE: "amber", INCONSISTENT: "loss",
};
const SEV: Record<string, "loss" | "amber" | "zinc" | "profit"> = { critical: "loss", warning: "amber", info: "zinc", positive: "profit" };
const STAGES = ["registered", "search", "screen", "forward"];

function Cycle({ c }: { c: Json }) {
  const ds = c.dev_summary;
  const keys: string[] = Object.keys(c.space ?? {});
  return (
    <Panel title={`Cycle ${c.cycle}`}
      subtitle={`${c.n_configs} configurations · data ${c.data?.bars?.toLocaleString()} bars (${fmt.time(c.data?.start_ts)} → ${fmt.time(c.data?.end_ts)}) · registration hash ${c.hash}`}
      right={<Badge color={VERDICT[c.verdict] ?? "zinc"}>{(c.verdict ?? "registered").replace(/_/g, " ").toLowerCase()}</Badge>}>
      <div className="flex items-center gap-2 text-[11px] mb-4">
        {STAGES.map((s, i) => (
          <span key={s} className={`px-2 py-1 rounded border ${STAGES.indexOf(c.stage) >= i ? "border-neon/40 text-white" : "border-white/10 text-zinc-600"}`}>
            {i + 1}. {s === "search" ? "search (dev)" : s === "screen" ? "screen (validation, 1 look)" : s === "forward" ? "forward (new data)" : s}
          </span>))}
      </div>
      {c.search && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-5 mb-4">
          <Stat label="Configurations with trades" value={`${ds?.with_trades ?? "—"} / ${ds?.configs ?? c.n_configs}`} />
          <Stat label="Profitable on dev" value={ds?.positive ?? 0} valueClass={ds?.positive ? "text-profit" : "text-loss"} sub="after costs" />
          <Stat label="Median per-trade net" value={fmt.bps(ds?.median_trade_bps)} valueClass={tone(ds?.median_trade_bps)} sub="configurations that traded" />
          <Stat label="Validation" value={c.screen ? `look #${c.screen.k}` : "untouched"} sub={c.screen ? `z ≥ ${fmt.num(c.screen.z_required, 2)} required` : "no candidate → no look spent"} />
        </div>)}
      {c.search?.reason && <div className="text-xs text-zinc-400 mb-3">{c.search.reason}</div>}
      {c.screen?.gates && (
        <div className="flex flex-wrap gap-2 mb-3 text-[11px]">{Object.entries(c.screen.gates).map(([g, ok]) =>
          <Badge key={g} color={ok ? "profit" : "loss"}>{g.replace(/_/g, " ")}</Badge>)}</div>)}
      {c.forward_status?.state === "collecting" && (
        <div className="text-xs text-zinc-400 mb-3">Forward validation: {fmt.num(c.forward_status.elapsed_days, 1)} of {c.forward_status.required_days} days elapsed. {c.forward_status.note}</div>)}
      {c.proposal_toml && (
        <div className="mb-3"><div className="text-xs text-profit mb-1">Validated proposal — apply by hand if you choose (EVOLVE never deploys):</div>
          <pre className="text-[11px] bg-black/40 rounded p-2 text-zinc-300">{c.proposal_toml}</pre></div>)}
      {c.dev_top?.length > 0 && (
        <div className="overflow-auto">
          <div className="text-[11px] text-zinc-500 mb-1">Best 10 configurations that traded, by dev net P&L ({c.n_configs - (ds?.with_trades ?? 0)} took no trades; every configuration is in dev_results.csv)</div>
          <table className="w-full text-xs num whitespace-nowrap [&_td]:px-2 [&_th]:px-2">
            <thead className="text-zinc-500"><tr className="text-left">{keys.map((k) => <th key={k} className="py-1">{k.split(".")[1]}</th>)}
              <th className="text-right">Trades</th><th className="text-right">Net P&L</th><th className="text-right">Per trade</th><th className="text-right">t</th><th className="text-right">Gross</th><th className="text-right">Costs</th></tr></thead>
            <tbody>{c.dev_top.map((r: Json) => (
              <tr key={r.i} className="border-t border-white/5">
                {keys.map((k) => <td key={k} className="py-1 text-zinc-300">{String(r[k])}</td>)}
                <td className="text-right">{r.trades}</td>
                <td className={`text-right ${tone(r.net_pnl)}`}>{fmt.usd(r.net_pnl)}</td>
                <td className={`text-right ${tone(r.mean_bps)}`}>{fmt.bps(r.mean_bps)}</td>
                <td className="text-right">{fmt.num(r.t, 2)}</td>
                <td className={`text-right ${tone(r.gross_pnl)}`}>{fmt.usd(r.gross_pnl)}</td>
                <td className="text-right text-zinc-400">{fmt.usd(r.costs)}</td>
              </tr>))}</tbody></table>
        </div>)}
    </Panel>
  );
}

function Analysis() {
  const runs = useApi<Json>("/api/backtests");
  const [target, setTarget] = useState("paper");
  const an = useApi<Json>(`/api/evolve/analyze/${target}`, [target]);
  const list: Json[] = (runs.data?.runs ?? []).filter((r: Json) => r.kind !== "SYNTHETIC");
  return (
    <Panel title="Performance analysis" subtitle="Fixed diagnostic rules over a backtest run or the paper ledger. Facts and thresholds only; parameter changes come only from validated cycles."
      right={<select value={target} onChange={(e) => setTarget(e.target.value)} className="bg-black/40 border border-white/10 rounded px-2 py-1 text-xs text-zinc-200">
        <option value="paper">Paper ledger (live)</option>
        {list.map((r) => <option key={r.run_id} value={r.run_id}>{r.run_id} · {r.strategy}{r.note ? ` · ${r.note.slice(0, 40)}` : ""}</option>)}
      </select>}>
      <ErrorNote error={an.error} />
      {an.data && Object.entries(an.data.splits as Record<string, Json>).map(([name, sp]) => (
        <div key={name} className="mb-4">
          <div className="text-xs text-zinc-300 mb-2 font-semibold uppercase tracking-wider">{name} · {sp.trades} trades
            {sp.net_pnl != null && <span className={`ml-3 normal-case ${tone(sp.net_pnl)}`}>net {fmt.usd(sp.net_pnl)} (gross {fmt.usd(sp.gross_pnl)}, costs {fmt.usd(sp.costs)})</span>}</div>
          <ul className="space-y-1">{sp.findings.map((f: Json, i: number) => (
            <li key={i} className="text-xs flex gap-2 items-start"><Badge color={SEV[f.severity] ?? "zinc"}>{f.severity}</Badge><span className="text-zinc-300">{f.text}</span></li>))}</ul>
        </div>))}
    </Panel>
  );
}

export default function EvolveView() {
  const ev = useApi<Json>("/api/evolve", [], 30000);
  const d = ev.data;
  return (
    <div className="flex flex-col gap-4">
      <Panel title="EVOLVE · validated improvement proposals"
        subtitle="Pre-registered cycles. Search on the development split, one screened look at validation (stricter with every cycle), then forward validation on market data that did not exist when the proposal was made. EVOLVE proposes; it never deploys, and it may not change risk limits, GUARDIAN or cost assumptions.">
        <ErrorNote error={ev.error} />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-5">
          <Stat label="Cycles" value={d?.cycles?.length ?? "—"} />
          <Stat label="Validated proposals" value={(d?.cycles ?? []).filter((c: Json) => c.deployable).length} />
          <Stat label="Validation looks spent" value={d?.validation_looks ?? "—"} sub="ledger across all cycles" />
          <Stat label="Next screen needs" value={d ? `z ≥ ${fmt.num(d.next_z, 2)}` : "—"} sub={d ? `α = ${(d.next_alpha * 100).toFixed(2)}% (alpha spending, total 5%)` : ""} />
        </div>
      </Panel>
      {(d?.cycles ?? []).map((c: Json) => <Cycle key={c.cycle} c={c} />)}
      <Analysis />
    </div>
  );
}
