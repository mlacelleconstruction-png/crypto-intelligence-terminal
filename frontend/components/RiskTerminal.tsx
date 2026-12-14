"use client";
import { useEffect, useState } from "react";
import { api, fmt, useApi, type Json } from "@/lib/api";
import { Badge, Button, ErrorNote, Panel, Stat } from "./ui";

const FIELDS: [string, string, string][] = [
  ["max_gross_exposure", "Max gross exposure (× equity)", "Total open notional cap"],
  ["max_position_fraction", "Max position size (× equity)", "Per-position cap"],
  ["max_daily_loss_frac", "Max daily loss (× day-start equity)", "Blocks new entries for the rest of the UTC day"],
  ["max_drawdown_frac", "Drawdown halt (× peak equity)", "Halts all new entries for the run"],
  ["min_quote_volume_30m", "Min 30m quote volume (USDT)", "Liquidity floor"],
];

export default function RiskTerminal({ onChange }: { onChange?: () => void }) {
  const r = useApi<Json>("/api/risk");
  const runs = useApi<Json>("/api/backtests");
  const [vals, setVals] = useState<Record<string, number>>(() => (r.data ? Object.fromEntries(FIELDS.map(([k]) => [k, r.data.risk[k]])) : {}));
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (r.data) setVals(Object.fromEntries(FIELDS.map(([k]) => [k, r.data.risk[k]]))); }, [r.data]);
  const stopped = r.data?.risk?.emergency_stop;
  const latest = runs.data?.runs?.find((x: Json) => x.kind === "HISTORICAL");

  async function saveLimits() {
    setErr(null); setSaved(false);
    try { await api("/api/risk", { method: "PUT", body: JSON.stringify(vals) }); setSaved(true); r.reload(); onChange?.(); }
    catch (e) { setErr((e as Error).message); }
  }
  async function toggleStop() {
    await api("/api/risk/emergency-stop", { method: "POST", body: JSON.stringify({ active: !stopped }) });
    r.reload(); onChange?.();
  }

  return (
    <div className="grid grid-cols-12 gap-4">
      <Panel className="col-span-12 xl:col-span-7" title="GUARDIAN risk limits" subtitle="Deterministic vetoes. Applied to every backtest; will apply to paper trading in Phase 2.">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {FIELDS.map(([k, label, hint]) => (
            <label key={k} className="flex flex-col gap-1"><span className="label">{label}</span>
              <input type="number" step="any" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: parseFloat(e.target.value) })} />
              <span className="text-[10px] text-zinc-500">{hint}</span></label>))}
          <div className="flex flex-col gap-1"><span className="label">Max simultaneous positions</span>
            <div className="num text-sm text-zinc-300">{r.data?.execution?.max_positions} <span className="text-[10px] text-zinc-500">(set per strategy)</span></div></div>
        </div>
        <div className="mt-4 flex items-center gap-3"><Button onClick={saveLimits}>Save limits</Button>{saved && <span className="text-xs text-profit">saved</span>}</div>
        <div className="mt-2"><ErrorNote error={err} /></div>
      </Panel>

      <div className="col-span-12 xl:col-span-5 flex flex-col gap-4">
        <Panel title="Emergency stop" subtitle="Vetoes every new entry in all simulations until released">
          <div className="flex items-center justify-between">
            <div className={`text-2xl font-bold tracking-widest ${stopped ? "text-loss" : "text-profit"}`}>{stopped ? "ENGAGED" : "RELEASED"}</div>
            <Button variant={stopped ? "ghost" : "danger"} onClick={toggleStop} className="px-6 py-3 text-sm">{stopped ? "Release" : "■ EMERGENCY STOP"}</Button>
          </div>
        </Panel>
        <Panel title="Operating status">
          <div className="space-y-2 text-xs">
            <div className="flex justify-between"><span className="text-zinc-400">Mode</span><Badge color="volt">historical simulation</Badge></div>
            <div className="flex justify-between"><span className="text-zinc-400">Paper trading</span><Badge color={r.data?.paper_trading === "RUNNING" ? "profit" : "zinc"}>{r.data?.paper_trading}</Badge></div>
            <div className="flex justify-between"><span className="text-zinc-400">Leverage</span><Badge color="profit">{r.data?.leverage}</Badge></div>
            <div className="flex justify-between gap-4"><span className="text-zinc-400">Live trading</span><span className="text-right text-zinc-300">{r.data?.live_trading}</span></div>
          </div>
        </Panel>
        <Panel title="Latest vetoes" subtitle={latest ? `run ${latest.run_id} · ${latest.headline.primary_split}` : "no run"}>
          {latest && <div className="grid grid-cols-3 gap-3">
            <Stat label="Opportunities" value={fmt.int(latest.headline.opportunities)} />
            <Stat label="Rejected" value={fmt.int(latest.headline.rejected)} valueClass="text-amber" />
            <Stat label="Max DD" value={fmt.pct(latest.headline.max_drawdown_pct)} valueClass="text-loss" />
          </div>}
        </Panel>
      </div>
    </div>
  );
}
