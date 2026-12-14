"use client";
import { motion } from "framer-motion";
import { useEffect, useMemo, useState } from "react";
import { api, fmt, tone, useApi, type Json } from "@/lib/api";
import { TimeChart } from "./charts";
import { Badge, Button, ErrorNote, Panel, Provenance, Stat } from "./ui";

export interface BacktestForm {
  strategy: string; assets: string[]; start_date: string; end_date: string; starting_capital: number;
  fee_bps: number; half_spread_bps: number; slippage_bps: number; position_fraction: number; max_positions: number;
  stop_loss_bps: number; take_profit_bps: number; hold_bars: number; allow_short: boolean; cost_multiple: number;
  k: number; bandwidth: number; novelty_threshold: number; agreement_threshold: number;
}

export function formToOverrides(f: BacktestForm): Json {
  return {
    data: { assets: f.assets, start_date: f.start_date, end_date: f.end_date },
    strategy: { name: f.strategy, allow_short: f.allow_short, cost_multiple: f.cost_multiple, hold_bars: f.hold_bars,
      stop_loss_bps: f.stop_loss_bps, take_profit_bps: f.take_profit_bps },
    execution: { starting_capital: f.starting_capital, fee_bps: f.fee_bps, half_spread_bps: f.half_spread_bps,
      slippage_bps: f.slippage_bps, position_fraction: f.position_fraction, max_positions: f.max_positions },
    memory: { k: f.k, bandwidth: f.bandwidth, novelty_threshold: f.novelty_threshold, agreement_threshold: f.agreement_threshold },
  };
}

export function defaultForm(defaults: Json, assets: string[]): BacktestForm {
  const s = defaults?.strategy ?? {}, e = defaults?.execution ?? {}, m = defaults?.memory ?? {};
  return {
    strategy: s.name ?? "memory_match", assets, start_date: "", end_date: "", starting_capital: e.starting_capital ?? 10000,
    fee_bps: e.fee_bps ?? 10, half_spread_bps: e.half_spread_bps ?? 1, slippage_bps: e.slippage_bps ?? 2,
    position_fraction: e.position_fraction ?? 0.1, max_positions: e.max_positions ?? 4, stop_loss_bps: s.stop_loss_bps ?? 80,
    take_profit_bps: s.take_profit_bps ?? 120, hold_bars: s.hold_bars ?? 6, allow_short: s.allow_short ?? false,
    cost_multiple: s.cost_multiple ?? 1, k: m.k ?? 40, bandwidth: m.bandwidth ?? 1, novelty_threshold: m.novelty_threshold ?? 1.4,
    agreement_threshold: m.agreement_threshold ?? 0.12,
  };
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return <label className="flex flex-col gap-1" title={hint}><span className="label">{label}</span>{children}</label>;
}

export function ParamEditor({ f, set, allAssets }: { f: BacktestForm; set: (f: BacktestForm) => void; allAssets: string[] }) {
  const num = (k: keyof BacktestForm, step = "any") => (
    <input type="number" step={step} value={f[k] as number} onChange={(e) => set({ ...f, [k]: parseFloat(e.target.value) })} />
  );
  return (
    <div className="space-y-4">
      <div>
        <div className="label mb-1">Cryptocurrencies</div>
        <div className="flex flex-wrap gap-1.5">
          {allAssets.map((a) => {
            const on = f.assets.includes(a);
            return <button key={a} onClick={() => set({ ...f, assets: on ? f.assets.filter((x) => x !== a) : [...f.assets, a] })}
              className={`rounded border px-2 py-0.5 text-[11px] num ${on ? "border-neon text-white bg-neon/15" : "border-edge text-zinc-500"}`}>{a}</button>;
          })}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Strategy"><select value={f.strategy} onChange={(e) => set({ ...f, strategy: e.target.value })}>
          <option value="memory_match">memory_match</option><option value="momentum_30m">momentum_30m (baseline)</option></select></Field>
        <Field label="Starting capital (USDT)">{num("starting_capital")}</Field>
        <Field label="Start date (UTC)" hint="empty = full stored dataset"><input type="date" value={f.start_date} onChange={(e) => set({ ...f, start_date: e.target.value })} /></Field>
        <Field label="End date (UTC, excl.)"><input type="date" value={f.end_date} onChange={(e) => set({ ...f, end_date: e.target.value })} /></Field>
      </div>
      <div className="label text-neon/80">Transaction costs</div>
      <div className="grid grid-cols-3 gap-3">
        <Field label="Fee / side (bp)">{num("fee_bps")}</Field>
        <Field label="Half spread (bp)" hint="assumption — no historical order book yet">{num("half_spread_bps")}</Field>
        <Field label="Slippage (bp)">{num("slippage_bps")}</Field>
      </div>
      <div className="label text-neon/80">Positions & exits</div>
      <div className="grid grid-cols-3 gap-3">
        <Field label="Size (× equity)">{num("position_fraction")}</Field>
        <Field label="Max positions">{num("max_positions", "1")}</Field>
        <Field label="Hold bars (5m)">{num("hold_bars", "1")}</Field>
        <Field label="Stop loss (bp)">{num("stop_loss_bps")}</Field>
        <Field label="Take profit (bp)">{num("take_profit_bps")}</Field>
        <Field label="Cost multiple" hint="require |E[r]| > multiple × round-trip cost">{num("cost_multiple")}</Field>
      </div>
      <label className="flex items-center gap-2 text-xs text-zinc-400"><input type="checkbox" checked={f.allow_short} onChange={(e) => set({ ...f, allow_short: e.target.checked })} />
        allow simulated shorts (off by default: spot, no borrowing)</label>
      <div className="label text-neon/80">MEMORY parameters (experimental)</div>
      <div className="grid grid-cols-4 gap-3">
        <Field label="k">{num("k", "1")}</Field>
        <Field label="Bandwidth h">{num("bandwidth")}</Field>
        <Field label="Novelty">{num("novelty_threshold")}</Field>
        <Field label="Agreement">{num("agreement_threshold")}</Field>
      </div>
    </div>
  );
}

export default function BacktestTerminal({ assets, initialForm, onRunDone }: { assets: string[]; initialForm?: BacktestForm | null; onRunDone?: () => void }) {
  const strategies = useApi<Json>("/api/strategies");
  const runs = useApi<Json>("/api/backtests");
  const [form, setForm] = useState<BacktestForm | null>(() => initialForm ?? (strategies.data ? defaultForm(strategies.data.defaults, assets) : null));
  const [unseal, setUnseal] = useState(false);
  const [synthetic, setSynthetic] = useState(false);
  const [job, setJob] = useState<Json>(null);
  const [err, setErr] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(() => runs.data?.runs?.[0]?.run_id ?? null);   // set when runs come from the snapshot seed
  const [split, setSplit] = useState("val");

  useEffect(() => { if (!form && strategies.data) setForm(defaultForm(strategies.data.defaults, assets)); }, [strategies.data, assets, form]);
  useEffect(() => { if (initialForm) setForm(initialForm); }, [initialForm]);
  useEffect(() => { if (!runId && runs.data?.runs?.length) setRunId(runs.data.runs[0].run_id); }, [runs.data, runId]);

  const run = useApi<Json>(runId ? `/api/backtests/${runId}` : null, [runId]);
  const trades = useApi<Json>(runId ? `/api/backtests/${runId}/trades?split=${split}` : null, [runId, split]);
  useEffect(() => { if (run.data && !run.data.results[split]) setSplit(run.data.headline.primary_split); }, [run.data, split]);

  async function start() {
    if (!form) return;
    setErr(null);
    try {
      let j = await api("/api/backtests", { method: "POST", body: JSON.stringify({ overrides: formToOverrides(form), unseal_test: unseal, synthetic, note: "dashboard run" }) });
      setJob(j);
      while (j.status === "queued" || j.status === "running") {
        await new Promise((r) => setTimeout(r, 700));
        j = await api(`/api/jobs/${j.job_id}`);
        setJob(j);
      }
      if (j.status === "error") setErr(j.message);
      else { await runs.reload(); setRunId(j.run_id); onRunDone?.(); }
    } catch (e) { setErr((e as Error).message); }
  }

  const s = run.data;
  const res = s?.results?.[split];
  const m = res?.metrics;
  const eq = s?.equity?.[split];
  const eqLines = useMemo(() => eq ? [
    { name: "Strategy equity", color: "#a855f7", area: true, points: eq.strategy.map((r: number[]) => [r[0], r[1]]) },
    { name: "Buy & hold equal weight", color: "#38bdf8", width: 1, points: eq.buy_and_hold.map((r: number[]) => [r[0], r[1]]) },
  ] : [], [eq]);
  const ddLines = useMemo(() => eq ? [
    { name: "Strategy drawdown %", color: "#f43f5e", area: true, points: eq.strategy.map((r: number[]) => [r[0], r[2]]) },
  ] : [], [eq]);
  const running = job && (job.status === "running" || job.status === "queued");
  const sq = res?.signal_quality;
  const bl = res?.baselines;

  return (
    <div className="grid grid-cols-12 gap-4">
      <Panel className="col-span-12 xl:col-span-4" title="Backtest configuration" subtitle="Historical simulation only · conservative next-open fills">
        {form ? <ParamEditor f={form} set={setForm} allAssets={assets} /> : <div className="text-xs text-zinc-500">loading…</div>}
        <div className="mt-4 space-y-2 border-t border-white/5 pt-3">
          <label className="flex items-center gap-2 text-xs text-zinc-400"><input type="checkbox" checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} />
            use SYNTHETIC random-walk data (pipeline demo, results labelled synthetic)</label>
          <label className="flex items-center gap-2 text-xs text-amber"><input type="checkbox" checked={unseal} onChange={(e) => setUnseal(e.target.checked)} />
            unseal final test period (logged; repeated use invalidates the hold-out)</label>
          <Button onClick={start} disabled={!form || running || !form.assets.length} className="w-full py-2">{running ? "Running…" : "▶ Run backtest"}</Button>
          {running && (
            <div>
              <div className="h-1.5 rounded bg-white/5 overflow-hidden"><motion.div className="h-full bg-gradient-to-r from-neon via-magenta to-volt" animate={{ width: `${(job.progress ?? 0) * 100}%` }} /></div>
              <div className="mt-1 text-[11px] text-zinc-400 num">{((job.progress ?? 0) * 100).toFixed(0)}% · {job.message}</div>
            </div>)}
          <ErrorNote error={err} />
        </div>
      </Panel>

      <div className="col-span-12 xl:col-span-8 flex flex-col gap-4">
        <Panel title="Results" right={<div className="flex items-center gap-2">
          <select value={runId ?? ""} onChange={(e) => setRunId(e.target.value)} className="max-w-72">
            {(runs.data?.runs ?? []).map((r: Json) => <option key={r.run_id} value={r.run_id}>{r.kind === "SYNTHETIC" ? "[SYN] " : ""}{r.run_id} · {r.strategy}</option>)}
          </select>
          {["dev", "val", "test"].map((k) => (
            <button key={k} disabled={!s?.results?.[k]} onClick={() => setSplit(k)}
              className={`rounded px-2 py-0.5 text-[11px] uppercase tracking-wider ${split === k ? "bg-neon/20 text-white border border-neon/60" : "text-zinc-500 border border-edge disabled:opacity-30"}`}>
              {k === "dev" ? "development" : k === "val" ? "validation (OOS)" : "sealed test"}</button>))}
        </div>} subtitle={s ? <span className="flex items-center gap-2 flex-wrap"><Provenance kind={s.kind} detail={`${s.data.source} · ${fmt.time(s.data.start_ts)} → ${fmt.time(s.data.end_ts)}`} />
          <span>split {fmt.time(s.data.start_ts + (res?.split?.start ?? 0) * 300000)} → {fmt.time(s.data.start_ts + (res?.split?.end ?? 0) * 300000)}</span>
          <Badge color={s.leakage_audit.violations === 0 ? "profit" : "loss"}>leakage audit {s.leakage_audit.violations === 0 ? "passed" : "FAILED"}</Badge>
          {!s.test_unsealed && <Badge color="zinc">test sealed</Badge>}</span> : ""}>
          <ErrorNote error={run.error} />
          {m && (
            <div className="grid grid-cols-3 md:grid-cols-5 xl:grid-cols-7 gap-4">
              <Stat label="Start balance" value={fmt.usd(m.starting_balance, 0)} />
              <Stat label="End balance" value={fmt.usd(m.ending_balance)} />
              <Stat label="Net P&L" value={fmt.usd(m.net_pnl)} valueClass={tone(m.net_pnl)} sub={fmt.pct(m.return_pct)} />
              <Stat label="Win rate" value={fmt.pct(m.win_rate_pct, 1, false)} sub={`${m.total_trades} trades`} />
              <Stat label="Profit factor" value={fmt.num(m.profit_factor)} />
              <Stat label="Expectancy" value={fmt.usd(m.expectancy_per_trade)} valueClass={tone(m.expectancy_per_trade)} sub={fmt.bps(m.expectancy_bps_on_notional)} />
              <Stat label="Max drawdown" value={fmt.pct(m.max_drawdown_pct)} valueClass="text-loss" />
              <Stat label="Avg duration" value={m.avg_trade_minutes == null ? "—" : `${m.avg_trade_minutes.toFixed(1)} min`} />
              <Stat label="Trading costs" value={fmt.usd(m.total_costs)} sub={`fees ${fmt.usd(m.total_fees)}`} />
              <Stat label="P&L before costs" value={fmt.usd(m.gross_pnl_before_costs)} valueClass={tone(m.gross_pnl_before_costs)} />
              <Stat label="Sharpe (ann.)" value={fmt.num(m.sharpe_annualized)} sub="from 5m equity" />
              <Stat label="Sortino (ann.)" value={fmt.num(m.sortino_annualized)} />
              <Stat label="Opportunities" value={fmt.int(m.opportunities)} sub={`${m.accepted} accepted`} />
              <Stat label="Rejected" value={fmt.int(m.rejected)} valueClass="text-amber" />
            </div>)}
        </Panel>
        <Panel title="Equity curve" subtitle="Scroll to zoom · drag to pan">{eqLines.length ? <TimeChart lines={eqLines} height={260} /> : <div className="text-xs text-zinc-500">no run selected</div>}</Panel>
        <Panel title="Drawdown">{ddLines.length ? <TimeChart lines={ddLines} height={150} /> : null}</Panel>
      </div>

      <Panel className="col-span-12 lg:col-span-4" title="Baseline comparison" subtitle="Same period, same costs">
        {bl && <table className="w-full text-xs num"><tbody>
          <tr className="border-b border-white/5"><td className="py-1.5 text-zinc-300">This strategy</td><td className={`text-right ${tone(m?.net_pnl)}`}>{fmt.usd(m?.net_pnl)}</td><td className="text-right text-zinc-500">{m?.total_trades} tr</td></tr>
          <tr className="border-b border-white/5"><td className="py-1.5 text-zinc-400">Buy & hold (equal wt)</td><td className={`text-right ${tone(bl.buy_and_hold_equal_weight?.net_pnl)}`}>{fmt.usd(bl.buy_and_hold_equal_weight?.net_pnl)}</td><td className="text-right text-zinc-500">DD {fmt.pct(bl.buy_and_hold_equal_weight?.max_drawdown_pct, 1)}</td></tr>
          {bl.momentum_30m && <tr className="border-b border-white/5"><td className="py-1.5 text-zinc-400">Naive 30m momentum</td><td className={`text-right ${tone(bl.momentum_30m.net_pnl)}`}>{fmt.usd(bl.momentum_30m.net_pnl)}</td><td className="text-right text-zinc-500">{bl.momentum_30m.total_trades} tr</td></tr>}
          {bl.random_timing && <tr><td className="py-1.5 text-zinc-400">Random timing ({bl.random_timing.seeds} seeds)</td><td className={`text-right ${tone(bl.random_timing.mean_net_pnl)}`}>{fmt.usd(bl.random_timing.mean_net_pnl)}</td><td className="text-right text-zinc-500">strategy pct {bl.random_timing.strategy_percentile}</td></tr>}
        </tbody></table>}
        {bl?.random_timing && <div className="mt-2 text-[11px] text-zinc-500">Random: {bl.random_timing.candidates_per_seed} random long entries per seed, same exits & Guardian. 5–95%: {fmt.usd(bl.random_timing.p05)} … {fmt.usd(bl.random_timing.p95)}</div>}
      </Panel>

      <Panel className="col-span-12 lg:col-span-4" title="MEMORY signal quality" subtitle="Realised labels joined after the fact">
        {sq?.match ? <div className="grid grid-cols-2 gap-3">
          <Stat label="MATCH signals" value={fmt.int(sq.match.count)} sub={`${sq.match.longs} long / ${sq.match.shorts} short`} />
          <Stat label="Directional hit rate" value={fmt.pct(sq.match.directional_hit_rate_pct, 2, false)} sub={`base rate up ${fmt.pct(sq.base_rate_up_pct, 1, false)}`} />
          <Stat label="Thinned hit rate" value={fmt.pct(sq.match.thinned_hit_rate_pct, 2, false)} sub={`n=${sq.match.thinned_count} non-overlapping`} />
          <Stat label="z vs coin flip" value={fmt.num(sq.match.thinned_z_vs_coinflip)} sub="thinned sample" />
          <Stat label="Realised edge" value={fmt.bps(sq.match.mean_directional_return_bps, 2)} sub={`predicted ${fmt.bps(sq.match.mean_predicted_edge_bps, 2)}`} />
          <Stat label="Spearman E[r] vs r" value={fmt.num(sq.spearman_expected_vs_realized, 4)} sub={`${fmt.int(sq.evaluated)} queries`} />
        </div> : <div className="text-xs text-zinc-500">no MATCH signals in this split</div>}
        {sq?.class_counts && <div className="mt-3 flex gap-2 text-[11px]">{Object.entries(sq.class_counts).map(([k, v]) => <Badge key={k} color={k === "MATCH" ? "profit" : k === "SPLIT" ? "amber" : "volt"}>{k} {fmt.int(v as number)}</Badge>)}</div>}
      </Panel>

      <Panel className="col-span-12 lg:col-span-4" title="Rejected opportunities" subtitle="Strategy filter + GUARDIAN vetoes">
        {m && <div className="space-y-1.5">{Object.entries(m.rejection_reasons ?? {}).sort((a, b) => (b[1] as number) - (a[1] as number)).map(([k, v]) => {
          const pct = ((v as number) / Math.max(m.opportunities, 1)) * 100;
          return <div key={k} className="text-[11px]"><div className="flex justify-between"><span className="text-zinc-300">{k}</span><span className="num text-zinc-400">{fmt.int(v as number)}</span></div>
            <div className="h-1 bg-white/5 rounded"><div className="h-1 rounded bg-amber/70" style={{ width: `${pct}%` }} /></div></div>;
        })}</div>}
        {m?.exit_reasons && <div className="mt-3 text-[11px] text-zinc-400">Exits: {Object.entries(m.exit_reasons).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>}
      </Panel>

      <Panel className="col-span-12" title="Trade ledger" subtitle={trades.data ? `${trades.data.total} trades in ${split}` : ""}>
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-[11px] num">
            <thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left">
              <th className="py-1">Entry (UTC)</th><th>Exit</th><th>Asset</th><th>Side</th><th className="text-right">Entry</th><th className="text-right">Exit</th>
              <th className="text-right">Notional</th><th className="text-right">Fees</th><th className="text-right">Spread+slip</th><th className="text-right">Net P&L</th><th className="text-right">Return</th><th>Exit reason</th><th className="text-right">Pred. E[r]</th></tr></thead>
            <tbody>
              {(trades.data?.trades ?? []).slice().reverse().map((t: Json, i: number) => (
                <tr key={i} className="border-t border-white/5">
                  <td className="py-1 text-zinc-400">{fmt.time(t.entry_ts)}</td><td className="text-zinc-500">{fmt.time(t.exit_ts).slice(11)}</td>
                  <td>{t.asset}</td><td className={t.direction > 0 ? "text-profit" : "text-loss"}>{t.direction > 0 ? "LONG" : "SHORT"}</td>
                  <td className="text-right">{fmt.price(t.entry_px)}</td><td className="text-right">{fmt.price(t.exit_px)}</td>
                  <td className="text-right">{fmt.usd(t.notional, 0)}</td><td className="text-right text-zinc-400">{fmt.usd(t.fees)}</td>
                  <td className="text-right text-zinc-400">{fmt.usd(t.spread_slippage)}</td>
                  <td className={`text-right ${tone(t.net_pnl)}`}>{fmt.usd(t.net_pnl)}</td><td className={`text-right ${tone(t.return_pct)}`}>{fmt.pct(t.return_pct)}</td>
                  <td>{t.exit_reason}</td><td className="text-right text-zinc-400">{t.sig_exp_ret != null ? fmt.bps(t.sig_exp_ret * 1e4) : "—"}</td>
                </tr>))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
