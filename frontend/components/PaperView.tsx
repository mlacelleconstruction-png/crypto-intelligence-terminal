"use client";
import { useMemo, useState } from "react";
import { SNAPSHOT, api, fmt, tone, useApi, type Json } from "@/lib/api";
import { TimeChart } from "./charts";
import { Badge, Button, ErrorNote, Panel, Provenance, Stat } from "./ui";

export default function PaperView() {
  const [tick, setTick] = useState(0);
  const pp = useApi<Json>("/api/paper?decisions=150", [tick], 5000);
  const lq = useApi<Json>("/api/liquidity?hours=24", [tick], 30000);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const strategies = useApi<Json>("/api/strategies");
  const [choice, setChoice] = useState<string>("");          // "" = keep current, "__default" = configured
  const sel = pp.data?.selection;
  const saved: Json[] = (strategies.data?.saved ?? []).filter((s: Json) =>
    ["memory_match", "momentum_30m", "momentum_engine", "rules"].includes(s.overrides?.strategy?.name));
  const runner = pp.data?.runner;
  const led = pp.data?.ledger;
  const running = runner?.state === "RUNNING";
  const st = led?.status;

  const curve = useMemo(() => (led?.equity_curve ?? []) as [number, number][], [led]);
  const control = async (what: "start" | "stop") => {
    setBusy(true);
    setErr(null);
    const body = what === "start" && choice ? (choice === "__default" ? { default: true } : { strategy_id: choice }) : undefined;
    try { await api(`/api/paper/${what}`, { method: "POST", ...(body ? { body: JSON.stringify(body) } : {}) }); setChoice(""); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); setTick(tick + 1); }
  };
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const d of (led?.decisions ?? []) as Json[]) for (const r of String(d.reasons || "accepted").split(";")) c[r] = (c[r] ?? 0) + 1;
    return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [led]);

  return (
    <div className="grid grid-cols-12 gap-4">
      <ErrorNote error={pp.error} />
      <Panel className="col-span-12" title="Paper trading · live public data"
        subtitle="Simulated fills under the backtest's exact rules. Market data from public Binance endpoints; no account, no keys, no orders are ever sent."
        right={<div className="flex items-center gap-2"><Provenance kind="PAPER" />
          <Badge color={running ? "profit" : "zinc"}>{running ? "loop running" : "loop stopped"}</Badge>
          {running ? <Button variant="ghost" disabled={busy} onClick={() => control("stop")}>Stop loop</Button>
            : <>
              <select value={choice} onChange={(e) => setChoice(e.target.value)} className="bg-black/40 border border-white/10 rounded px-2 py-1 text-xs text-zinc-200 max-w-56">
                <option value="">Strategy: {sel ? sel.name : `configured (${pp.data?.default_strategy ?? "…"})`}</option>
                {sel && <option value="__default">configured default ({pp.data?.default_strategy})</option>}
                {saved.filter((s) => s.id !== sel?.strategy_id).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.overrides.strategy.name})</option>)}
              </select>
              <Button disabled={busy} onClick={() => control("start")}>Start loop</Button></>}</div>}>
        <div className="mb-3 text-xs text-zinc-400">
          Trading: <span className="text-white font-semibold">{runner?.selection?.name ?? sel?.name ?? pp.data?.default_strategy}</span>
          {(runner?.selection?.description ?? sel?.description) && <span className="num"> · {runner?.selection?.description ?? sel?.description}</span>}
          {led?.trade_assets && <span> · assets {led.trade_assets.join(", ")}</span>}
          <span className="text-zinc-500"> · costs, sizing and risk limits always come from the configuration and Risk tab. Switching strategy archives the current ledger.</span>
        </div>
        <ErrorNote error={err} />
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-5">
          <Stat label="Paper equity" value={fmt.usd(led?.equity)} sub={led ? `from ${fmt.usd(led.starting_capital, 0)}` : "no ledger yet"} />
          <Stat label="Paper P&L" value={fmt.usd(led?.net_pnl)} valueClass={tone(led?.net_pnl)} sub={`${led?.n_trades ?? 0} closed trades`} />
          <Stat label="Open positions" value={fmt.int(led?.open_positions?.length)} sub={led?.strategy ?? ""} />
          <Stat label="Newest bar" value={st ? fmt.time(st.newest_bar_ts) : "—"} sub={st ? `${st.newest_bar_age_min} min old` : ""} />
          <Stat label="Feed" value={st?.state === "running" ? "fresh" : st?.state === "feed_stale" ? "STALE" : "—"}
            valueClass={st?.state === "feed_stale" ? "text-loss" : "text-profit"} sub={st?.stale_assets?.length ? `stale: ${st.stale_assets.join(", ")}` : "stale guard 15 min"} />
          <Stat label="Calibrator" value={led?.calibrator ? `slope ${fmt.num(led.calibrator.slope, 3)}` : "warming up"}
            sub={led?.calibrator ? `${fmt.int(led.calibrator.n)} labelled signals` : ""} />
          <Stat label="Guardian" value={led?.emergency_stop ? "EMERGENCY STOP" : led?.halted_reason ?? "armed"}
            valueClass={led?.emergency_stop || led?.halted_reason ? "text-loss" : "text-profit"} sub="vets every paper order" />
        </div>
        {runner?.error && <div className="mt-3 text-xs text-loss">Last loop error: {runner.error}</div>}
        {runner?.state === "RUNNING" && runner?.phase === "starting" && <div className="mt-2 text-[11px] text-amber">Loop starting: loading 30 days of history and seeding MEMORY (about a minute)…</div>}
        {runner?.state === "RUNNING" && runner?.phase !== "starting" && <div className="mt-2 text-[11px] text-zinc-500">{SNAPSHOT && "at snapshot time: "}heartbeat {runner.heartbeat_age_s}s ago · last tick {runner.tick?.seconds}s · next bar close {fmt.time(runner.next_bar_close_ms)}</div>}
      </Panel>

      <Panel className="col-span-12 xl:col-span-8" title="Paper equity" subtitle="Marked at each completed 5-minute bar since the loop started">
        {curve.length > 1 ? <TimeChart lines={[{ name: "paper equity", color: "#a855f7", points: curve, area: true }]} height={260} />
          : <div className="text-xs text-zinc-500 py-10 text-center">Equity curve appears after a few live bars.</div>}
      </Panel>
      <Panel className="col-span-12 xl:col-span-4" title="Why candidates were rejected" subtitle="Most recent 150 decisions">
        {counts.length ? <div className="space-y-1.5">{counts.map(([r, n]) => (
          <div key={r} className="flex justify-between text-xs"><span className={r === "accepted" ? "text-profit" : "text-zinc-300"}>{r.replace(/_/g, " ")}</span><span className="num text-zinc-400">{n}</span></div>))}</div>
          : <div className="text-xs text-zinc-500">No MATCH signals yet. MEMORY only proposes trades on confident pattern matches.</div>}
      </Panel>

      <Panel className="col-span-12 xl:col-span-6" title="Open paper positions">
        <table className="w-full text-xs num"><thead className="text-zinc-500"><tr className="text-left"><th className="py-1">Asset</th><th>Entry</th><th className="text-right">Entry px</th><th className="text-right">Mark</th><th className="text-right">Stop / target</th><th className="text-right">Unrealised</th></tr></thead>
          <tbody>{(led?.open_positions ?? []).map((p: Json) => (
            <tr key={p.asset} className="border-t border-white/5"><td className="py-1">{p.asset} {p.direction > 0 ? "long" : "short"}</td><td>{fmt.time(p.entry_ts)}</td>
              <td className="text-right">{fmt.price(p.entry_px)}</td><td className="text-right">{fmt.price(p.mark)}</td>
              <td className="text-right">{fmt.price(p.sl)} / {fmt.price(p.tp)}</td><td className={`text-right ${tone(p.unrealised)}`}>{fmt.usd(p.unrealised)}</td></tr>))}</tbody></table>
        {!led?.open_positions?.length && <div className="text-xs text-zinc-500 pt-2">None.</div>}
      </Panel>
      <Panel className="col-span-12 xl:col-span-6" title="Closed paper trades">
        <div className="max-h-64 overflow-auto"><table className="w-full text-xs num"><thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left"><th className="py-1">Asset</th><th>Exit</th><th>Reason</th><th className="text-right">Net P&L</th><th className="text-right">Return</th></tr></thead>
          <tbody>{[...(led?.trades ?? [])].reverse().map((t: Json, i: number) => (
            <tr key={i} className="border-t border-white/5"><td className="py-1">{t.asset}</td><td>{fmt.time(t.exit_ts)}</td><td>{t.exit_reason}</td>
              <td className={`text-right ${tone(t.net_pnl)}`}>{fmt.usd(t.net_pnl)}</td><td className={`text-right ${tone(t.return_pct)}`}>{fmt.pct(t.return_pct)}</td></tr>))}</tbody></table></div>
        {!led?.trades?.length && <div className="text-xs text-zinc-500 pt-2">None yet.</div>}
      </Panel>

      <Panel className="col-span-12" title="LIQUIDITY · measured order books (last 24 h)"
        subtitle={`Recorded every minute from public L2 snapshots (1,000 levels). The backtest assumes ${fmt.num(lq.data?.assumed_cost_per_side_bps ?? 3, 1)} bp spread + slippage per side; "$1k cost" is a $1,000 market order walked through the book, vs mid.`}
        right={<Provenance kind="LIVE PUBLIC DATA" />}>
        <table className="w-full text-xs num"><thead className="text-zinc-500"><tr className="text-left"><th className="py-1">Asset</th><th className="text-right">Snapshots</th><th className="text-right">Median spread</th><th className="text-right">p90 spread</th><th className="text-right">vs assumed</th><th className="text-right">$1k cost (median / p90)</th><th className="text-right">Depth ±10 bp</th><th className="text-right">Book imbalance</th><th className="text-right">Funding (8h)</th><th className="text-right">Perp basis</th><th className="text-right">Open interest</th></tr></thead>
          <tbody>{(lq.data?.summary ?? []).map((s: Json) => {
            const d = (lq.data?.latest_derivatives ?? []).find((x: Json) => x.asset === s.asset);
            const ratio = s.spread_bps_median / s.assumed_spread_bps;
            return (
              <tr key={s.asset} className="border-t border-white/5"><td className="py-1">{s.asset}</td><td className="text-right">{fmt.int(s.snapshots)}</td>
                <td className="text-right">{fmt.num(s.spread_bps_median, 2)} bp</td><td className="text-right">{fmt.num(s.spread_bps_p90, 2)} bp</td>
                <td className={`text-right ${ratio > 1 ? "text-loss" : "text-profit"}`}>{fmt.num(ratio, 1)}×</td>
                <td className={`text-right ${s.cost_1k_bps_median == null ? "" : s.cost_1k_bps_p90 == null || s.cost_1k_bps_p90 > s.assumed_cost_per_side_bps ? "text-loss" : "text-profit"}`}>
                  {s.cost_1k_bps_median == null ? "—" : `${fmt.num(s.cost_1k_bps_median, 2)} / ${s.cost_1k_bps_p90 == null ? "thin" : fmt.num(s.cost_1k_bps_p90, 2)} bp`}</td>
                <td className="text-right">{s.depth_10bp_usd_median == null ? "—" : fmt.usd(s.depth_10bp_usd_median, 0)}</td><td className={`text-right ${tone(s.imbalance_10bp_mean)}`}>{fmt.num(s.imbalance_10bp_mean, 2)}</td>
                <td className={`text-right ${tone(d?.funding_rate)}`}>{d ? fmt.pct(d.funding_rate * 100, 4) : "—"}</td>
                <td className={`text-right ${tone(d?.basis_bps)}`}>{d ? fmt.bps(d.basis_bps) : "—"}</td>
                <td className="text-right">{d ? fmt.usd(d.open_interest_usd / 1e6, 0) + "M" : "—"}</td></tr>);
          })}</tbody></table>
        {!lq.data?.summary?.length && <div className="text-xs text-zinc-500 pt-2">No snapshots recorded yet. They start with the paper loop.</div>}
        {(() => {
          const st = lq.data?.study005;
          if (!st || st.error) return null;
          if (st.complete && st.primary) return <div className="mt-3 text-[11px] text-zinc-400">Study 005 complete ({st.label}). Verdicts: {st.primary.map((p: Json) => `${p.asset} ${p.verdict}`).join(" · ")}</div>;
          if (st.window_closed) return <div className="mt-3 text-[11px] text-amber">Studies 005 (LIQUIDITY) and 006 (ORDER FLOW, book imbalance): data collection is complete. The analysis runs by itself (scheduled task, hourly until done); verdicts will appear here.</div>;
          const n = Math.min(...Object.values(st.snapshots_per_asset ?? { x: 0 }).map(Number));
          return <div className="mt-3 text-[11px] text-amber">Studies 005 (LIQUIDITY) and 006 (ORDER FLOW, book imbalance), pre-registered, collecting: day {fmt.num(st.days_elapsed ?? 0, 1)} of ≥ {st.min_days}; fewest snapshots per asset {fmt.int(n)} of {fmt.int(st.min_snapshots)}. The table above is live monitoring; both studies use only the full window.</div>;
        })()}
      </Panel>

      <Panel className="col-span-12" title="Recent paper decisions" subtitle="Every MEMORY MATCH is logged with the reason it was or wasn't traded">
        <div className="max-h-80 overflow-auto"><table className="w-full text-[11px] num"><thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left"><th className="py-1">Bar</th><th>Asset</th><th>Dir</th><th>Status</th><th>By</th><th>Reason</th><th className="text-right">Calibrated E[r]</th></tr></thead>
          <tbody>{(led?.decisions ?? []).map((d: Json, i: number) => (
            <tr key={i} className="border-t border-white/5"><td className="py-1">{fmt.time(d.ts)}</td><td>{d.asset}</td><td>{d.direction > 0 ? "long" : "short"}</td>
              <td><Badge color={d.status === "ACCEPTED" ? "profit" : "zinc"}>{d.status}</Badge></td><td>{d.source || "GUARDIAN"}</td>
              <td className="text-zinc-400">{String(d.reasons || "—").replace(/_/g, " ")}</td><td className="text-right">{fmt.bps(d.exp_ret != null ? d.exp_ret * 1e4 : null, 2)}</td></tr>))}</tbody></table></div>
      </Panel>
    </div>
  );
}
