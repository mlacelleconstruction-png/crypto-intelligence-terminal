"use client";
import { useMemo, useState } from "react";
import { fmt, tone, useApi, type Json } from "@/lib/api";
import { PlotlyView } from "./charts";
import { Badge, ErrorNote, Panel, Provenance, Stat } from "./ui";

function Criterion({ label, pass, detail }: { label: string; pass?: boolean | null; detail: string }) {
  return (
    <div className="rounded-lg border border-white/5 bg-black/30 p-3">
      <div className="flex items-center justify-between"><span className="label">{label}</span>
        {pass == null ? <Badge color="zinc">pending</Badge> : <Badge color={pass ? "profit" : "loss"}>{pass ? "pass" : "fail"}</Badge>}</div>
      <div className="mt-1 text-[11px] text-zinc-400">{detail}</div>
    </div>
  );
}

export default function ResearchView() {
  const [sid, setSid] = useState("007");
  const st = useApi<Json>(`/api/studies/${sid}`, [sid], 15000);
  const s3 = sid !== "002";
  const mom = sid === "004";
  const flow = sid === "007";
  const sig = mom || flow;                 // signal studies (no MEMORY neighbour search)
  const [showProto, setShowProto] = useState(false);
  const s = st.data;
  const v = s?.validation;
  const sel = s?.selection?.selected;

  const scatter = useMemo(() => {
    if (!s?.scatter) return null;
    const pts = s.scatter as Json[];
    const mk = (fset: string, color: string, name: string) => {
      const p = pts.filter((r) => r.feature_set === fset);
      return { type: "scattergl", mode: "markers", name, x: p.map((r) => r.dev_t), y: p.map((r) => r.val_t),
        text: p.map((r) => `H=${r.H} n=${r.dev_n}`), marker: { size: 5, color, opacity: 0.6 } };
    };
    const traces: Json[] = mom ? [mk("trend", "#a855f7", "trend"), mk("accel", "#38bdf8", "acceleration"), mk("breakout", "#f59e0b", "breakout")]
      : flow ? [mk("continuation", "#a855f7", "follow taker flow"), mk("reversal", "#38bdf8", "fade taker flow")] : [mk("returns6", "#a855f7", "returns only"), mk("returns6+context", "#38bdf8", "returns + context")];
    if (sel) traces.push({ type: "scatter", mode: "markers", name: "selected (by dev)", x: [sel.dev_t],
      y: [v?.validation_signal?.t ?? null], marker: { size: 14, color: "#e040fb", symbol: "star", line: { color: "#fff", width: 1 } } });
    return traces;
  }, [s, sel, v, mom, flow]);
  const layout = useMemo(() => ({
    margin: { l: 50, r: 10, t: 10, b: 40 }, xaxis: { title: { text: "development t-stat (used for selection)" }, gridcolor: "#1f1f30", zerolinecolor: "#444" },
    yaxis: { title: { text: "validation t-stat" }, gridcolor: "#1f1f30", zerolinecolor: "#444" },
    shapes: [{ type: "line", x0: -6, x1: 8, y0: 1.96, y1: 1.96, line: { color: "#10b981", dash: "dot", width: 1 } }],
  }), []);

  const vs = v?.validation_signal;
  return (
    <div className="grid grid-cols-12 gap-4">
      <ErrorNote error={st.error} />
      <div className="col-span-12 flex flex-wrap gap-2">
        {[["007", "Study 007 · ORDER FLOW: taker flow"], ["004", "Study 004 · MOMENTUM engine"], ["003", "Study 003 · 2-year history, excess over drift"], ["002", "Study 002 · 80-day parameter & calibration"]].map(([id, name]) => (
          <button key={id} onClick={() => setSid(id)} className={`whitespace-nowrap rounded-lg border px-3 py-1.5 text-xs ${sid === id ? "border-neon/60 bg-neon/10 text-neon" : "border-white/10 text-zinc-400 hover:text-zinc-200"}`}>{name}</button>))}
      </div>
      <Panel className="col-span-12" title={flow ? "Study 007 · ORDER FLOW: does taker (aggressor) buying or selling predict excess returns?" : mom ? "Study 004 · MOMENTUM engine: trend, acceleration, breakout, volume & volatility gates"
        : s3 ? "Study 003 · MEMORY on 2 years of history, scored as excess over the market" : "Study 002 · MEMORY parameter & calibration study"}
        subtitle={`Pre-registered protocol committed before any result. Selection on development only; validation used once; test sealed. Metric: ${s?.metric ?? "raw forward return"}.`}
        right={<div className="flex items-center gap-2"><Provenance kind="HISTORICAL" /><Badge color={s?.status === "validated" ? "profit" : "amber"}>{s?.status ?? "…"}</Badge>
          <button className="text-[11px] text-neon hover:underline" onClick={() => setShowProto(!showProto)}>{showProto ? "hide" : "show"} protocol</button></div>}>
        {showProto && <pre className="mb-4 max-h-80 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-[11px] text-zinc-400">{s?.protocol}</pre>}
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-5">
          <Stat label="Configurations searched" value={fmt.int(s?.configs)} sub={flow ? "lookback · z · horizon · sign" : mom ? "trend · accel · breakout" : `${s?.engines?.length ?? 0} neighbour searches`} />
          <Stat label="Selected horizon" value={sel ? `${sel.H * 5} min` : "—"} sub={sel && !sig ? `${sel.feature_set}` : ""} />
          {flow ? <Stat label="Selected signal" value={sel ? `taker flow ${sel.L * 5}m` : "—"} sub={sel ? `${sel.sign < 0 ? "reversal: buy after selling" : "continuation: buy after buying"} · |z| ≥ ${sel.threshold}` : ""} />
            : mom ? <Stat label="Selected signal" value={sel ? `${sel.family} ${sel.param}` : "—"} sub={sel ? `${sel.sign < 0 ? "reversal" : "continuation"} · gate ${sel.gate}${sel.family === "breakout" ? "" : ` · ≥${sel.threshold}`}` : ""} />
            : <Stat label="Selected k / h" value={sel ? `${sel.k} / ${sel.bandwidth}` : "—"} sub={sel ? `agree ${sel.agreement} · novelty q${sel.novelty_q}` : ""} />}
          <Stat label="Dev t (selection)" value={fmt.num(sel?.dev_t)} sub={sel ? `${fmt.bps(sel.dev_mean_bps)} · n=${sel.dev_n}` : ""} />
          <Stat label="Validation t" value={fmt.num(vs?.t)} valueClass={tone(vs?.t)} sub={vs ? `${fmt.bps(vs.mean_bps)} · n=${vs.n}` : "not yet run"} />
          <Stat label="Dev↔val t correlation" value={fmt.num(s?.dev_val_t_correlation, 3)} sub="across all configs" />
        </div>
      </Panel>

      {s?.part_a && <Panel className="col-span-12" title="Part A · confirmatory test of two pre-specified configs (no tuning)"
        subtitle={`${flow ? "1 h buy-pressure continuation (1 h hold) and 5 min sell-burst reversal (30 min hold)" : mom ? "4 h trend continuation (1 h hold) and 30 min reversal" : "30-min horizon"} · development + validation combined · excess over the cross-sectional mean · Holm-corrected one-sided tests`}>
        <table className="w-full text-xs num"><thead className="text-zinc-500"><tr className="text-left"><th className="py-1">Config</th><th className="text-right">n</th><th className="text-right">Excess mean</th><th className="text-right">Excess t</th><th className="text-right">p (one-sided)</th><th className="text-right">Raw mean</th><th className="text-right">Short excess (diag.)</th><th className="text-right">Result</th></tr></thead>
          <tbody>{Object.entries(s.part_a as Record<string, Json>).map(([n, r]) => (
            <tr key={n} className="border-t border-white/5"><td className="py-1">{n.replace(/_/g, " ")}</td><td className="text-right">{r.excess?.n}</td>
              <td className={`text-right ${tone(r.excess?.mean_bps)}`}>{fmt.bps(r.excess?.mean_bps)}</td><td className="text-right">{fmt.num(r.excess?.t)}</td>
              <td className="text-right">{fmt.num(r.p_one_sided, 4)}</td><td className={`text-right ${tone(r.raw?.mean_bps)}`}>{fmt.bps(r.raw?.mean_bps)}</td>
              <td className={`text-right ${tone(r.short_excess_diagnostic?.mean_bps)}`}>{r.short_excess_diagnostic ? fmt.bps(r.short_excess_diagnostic.mean_bps) : "n/a"}</td>
              <td className="text-right"><Badge color={r.pass ? "profit" : "loss"}>{r.pass ? "pass" : "fail"}</Badge></td></tr>))}</tbody></table>
      </Panel>}

      <Panel className="col-span-12 xl:col-span-7" title="Does development performance predict validation?" subtitle="Each dot is one configuration. Dotted line = significance threshold t = 1.96.">
        {scatter ? <PlotlyView data={scatter} layout={layout} height={380} /> : <div className="text-xs text-zinc-500">study still running…</div>}
      </Panel>

      <div className="col-span-12 xl:col-span-5 flex flex-col gap-4">
        <Panel title="Pre-registered success criteria" subtitle="All three must pass before the sealed test may be opened">
          <div className="space-y-2">
            <Criterion label="S1 statistical" pass={v?.criteria?.S1_statistical} detail={`validation thinned long ${sig ? "signal" : "MATCH"} ${s3 ? "excess " : ""}mean > 0 with t > 1.96`} />
            <Criterion label="S2 economic (taker)" pass={v?.criteria?.S2_economic_taker} detail={`mean > 26 bp round trip · net ${fmt.bps(v?.taker_net_bps)} (maker upper bound ${fmt.bps(v?.maker_upper_bound_net_bps)})`} />
            {flow ? <Criterion label="S3 breadth" pass={v?.criteria?.S3_breadth} detail={v ? `validation excess > 0 in ${Object.values(v.validation_excess_by_asset_bps ?? {}).filter((x: Json) => x != null && x > 0).length} of 8 assets (need ≥ 6)` : "validation excess > 0 in ≥ 6 of 8 assets"} /> :
            <Criterion label="S3 trading" pass={v?.criteria?.S3_trading} detail={v ? `${mom ? "" : "calibrated "}backtest net ${fmt.usd(v.selected_val_metrics?.net_pnl)} (${v.selected_val_metrics?.total_trades ?? 0} trades) vs random p95 ${fmt.usd(v.selected_val_random?.p95)}` : "calibrated backtest beats random-timing p95"} />}
          </div>
          {v && <div className="mt-3 text-xs">Test split: <Badge color={v.test_split === "SEALED" ? "zinc" : "profit"}>{v.test_split}</Badge></div>}
        </Panel>
        {!sig && <Panel title="Calibration (validation, Brier score — lower is better)">
          {v ? <table className="w-full text-xs num"><thead className="text-zinc-500"><tr className="text-left"><th>Config</th><th className="text-right">Raw</th><th className="text-right">Walk-forward calibrated</th><th className="text-right">Constant rate*</th></tr></thead><tbody>
            {[["Selected", v.selected_calibration], ...(v.baseline_calibration ? [["Spec defaults", v.baseline_calibration]] : [])].map(([n, c]: Json) => (
              <tr key={n} className="border-t border-white/5"><td className="py-1">{n}</td><td className="text-right">{fmt.num(c?.raw, 4)}</td>
                <td className={`text-right ${c && c.calibrated < c.raw ? "text-profit" : "text-loss"}`}>{fmt.num(c?.calibrated, 4)}</td><td className="text-right text-zinc-500">{fmt.num(c?.constant_base_rate, 4)}</td></tr>))}
          </tbody></table> : <div className="text-xs text-zinc-500">runs after validation</div>}
          <div className="mt-2 text-[10px] text-zinc-500">*in-sample constant forecast at the period&apos;s own up-rate — an optimistic reference.</div>
        </Panel>}
      </div>

      <Panel className="col-span-12 xl:col-span-5" title="By horizon and feature set" subtitle={`configs with ≥${s3 ? 300 : 200} thinned dev signals${s3 ? " · means are excess over market" : ""}`}>
        <table className="w-full text-xs num"><thead className="text-zinc-500"><tr className="text-left"><th className="py-1">Horizon</th><th>{flow ? "Direction" : mom ? "Family" : "Features"}</th><th className="text-right">Best dev t</th><th className="text-right">Median dev mean</th><th className="text-right">Median val mean</th></tr></thead>
          <tbody>{(s?.by_horizon ?? []).map((r: Json, i: number) => (
            <tr key={i} className="border-t border-white/5"><td className="py-1">{r.H * 5} min</td><td>{r.feature_set}</td><td className="text-right">{fmt.num(r.best_dev_t)}</td>
              <td className={`text-right ${tone(r.median_dev_mean_bps)}`}>{fmt.bps(r.median_dev_mean_bps)}</td><td className={`text-right ${tone(r.median_val_mean_bps)}`}>{fmt.bps(r.median_val_mean_bps)}</td></tr>))}</tbody></table>
        {s?.best_on_validation_for_reference && <div className="mt-3 text-[11px] text-amber/90">
          Reference only: the best config <i>picked on validation</i> shows t = {fmt.num(s.best_on_validation_for_reference.val_t)} ({fmt.bps(s.best_on_validation_for_reference.val_mean_bps)}). Choosing it would be selection bias across {s.configs} tries.</div>}
      </Panel>

      <Panel className="col-span-12 xl:col-span-7" title="Top 25 configurations by development t-stat">
        <div className="max-h-96 overflow-auto"><table className="w-full text-[11px] num">
          <thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left"><th className="py-1">H</th>{sig ? <th>Signal</th> : <><th>Features</th><th>k</th><th>h</th><th>nov q</th><th>agree</th></>}<th className="text-right">dev n</th><th className="text-right">dev mean</th><th className="text-right">dev t</th><th className="text-right">val n</th><th className="text-right">val mean</th><th className="text-right">val t</th></tr></thead>
          <tbody>{(s?.top_by_dev ?? []).map((r: Json, i: number) => (
            <tr key={i} className={`border-t border-white/5 ${i === 0 ? "bg-neon/10" : ""}`}><td className="py-1">{r.H * 5}m</td>{sig ? <td>{r.label}</td> : <><td>{r.feature_set === "returns6" ? "ret" : "ret+ctx"}</td><td>{r.k}</td><td>{r.bandwidth}</td><td>{r.novelty_q}</td><td>{r.agreement}</td></>}
              <td className="text-right">{r.dev_n}</td><td className={`text-right ${tone(r.dev_mean_bps)}`}>{fmt.bps(r.dev_mean_bps)}</td><td className="text-right">{fmt.num(r.dev_t)}</td>
              <td className="text-right">{r.val_n}</td><td className={`text-right ${tone(r.val_mean_bps)}`}>{fmt.bps(r.val_mean_bps)}</td><td className={`text-right ${tone(r.val_t)}`}>{fmt.num(r.val_t)}</td></tr>))}</tbody></table></div>
      </Panel>
    </div>
  );
}
