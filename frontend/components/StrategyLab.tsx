"use client";
import { useEffect, useState } from "react";
import { api, fmt, tone, useApi, type Json } from "@/lib/api";
import { defaultForm, formToOverrides, ParamEditor, type BacktestForm } from "./BacktestTerminal";
import { Badge, Button, ErrorNote, Panel } from "./ui";

function overridesToForm(o: Json, base: BacktestForm): BacktestForm {
  return { ...base, ...(o.strategy?.name ? { strategy: o.strategy.name } : {}), ...o.strategy, ...o.execution, ...o.memory,
    assets: o.data?.assets ?? base.assets, start_date: o.data?.start_date ?? "", end_date: o.data?.end_date ?? "", strategy: o.strategy?.name ?? base.strategy };
}

export default function StrategyLab({ assets, openInBacktest }: { assets: string[]; openInBacktest: (f: BacktestForm) => void }) {
  const st = useApi<Json>("/api/strategies");
  const runs = useApi<Json>("/api/backtests");
  const [form, setForm] = useState<BacktestForm | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [nl, setNl] = useState("");
  const [cmp, setCmp] = useState<string[]>([]);
  useEffect(() => { if (!form && st.data) setForm(defaultForm(st.data.defaults, assets)); }, [st.data, assets, form]);

  async function save() {
    if (!form) return;
    setErr(null); setMsg(null);
    try {
      await api("/api/strategies", { method: "POST", body: JSON.stringify({ name, description: desc, overrides: formToOverrides(form) }) });
      setMsg(`Saved “${name}”.`); st.reload();
    } catch (e) { setErr((e as Error).message); }
  }
  async function del(id: string) { await api(`/api/strategies/${id}`, { method: "DELETE" }); st.reload(); }
  const [nlRes, setNlRes] = useState<Json>(null);
  const [nlName, setNlName] = useState("");
  const [nlErr, setNlErr] = useState<string | null>(null);
  const [nlMsg, setNlMsg] = useState<string | null>(null);
  const [job, setJob] = useState<Json>(null);
  async function tryNl() {
    setNlErr(null); setNlMsg(null);
    try { setNlRes(await api("/api/strategies/natural-language", { method: "POST", body: JSON.stringify({ text: nl }) })); }
    catch (e) { setNlErr((e as Error).message); }
  }
  async function saveNl() {
    setNlErr(null); setNlMsg(null);
    try {
      const rec = await api("/api/strategies/natural-language/save", { method: "POST", body: JSON.stringify({ text: nl, name: nlName }) });
      setNlMsg(`Saved “${rec.name}”. Backtest it before trusting it.`); st.reload();
    } catch (e) { setNlErr((e as Error).message); }
  }
  async function backtestSaved(id: string) {
    setNlErr(null);
    try {
      let j = await api("/api/backtests", { method: "POST", body: JSON.stringify({ strategy_id: id, note: `rule strategy ${id}` }) });
      setJob({ ...j, sid: id });
      while (j.status === "queued" || j.status === "running") {
        await new Promise((r) => setTimeout(r, 1500));
        j = await api(`/api/jobs/${j.job_id}`);
        setJob({ ...j, sid: id });
      }
      if (j.status === "done") {
        const s = await api(`/api/backtests/${j.run_id}`);
        setJob({ ...j, sid: id, summary: s });
        runs.reload();
      } else setNlErr(j.message);
    } catch (e) { setNlErr((e as Error).message); }
  }
  const compared = (runs.data?.runs ?? []).filter((r: Json) => cmp.includes(r.run_id));

  return (
    <div className="grid grid-cols-12 gap-4">
      <Panel className="col-span-12 xl:col-span-5" title="Strategy configuration" subtitle="Parameters are validated by the backend before saving">
        {form && <ParamEditor f={form} set={setForm} allAssets={assets} />}
        <div className="mt-4 grid grid-cols-2 gap-3 border-t border-white/5 pt-3">
          <input placeholder="strategy name" value={name} onChange={(e) => setName(e.target.value)} />
          <input placeholder="description" value={desc} onChange={(e) => setDesc(e.target.value)} />
          <Button onClick={save} disabled={!name || !form}>Save strategy</Button>
          <Button variant="ghost" onClick={() => form && openInBacktest(form)} disabled={!form}>Open in backtest terminal →</Button>
        </div>
        {msg && <div className="mt-2 text-xs text-profit">{msg}</div>}
        <div className="mt-2"><ErrorNote error={err} /></div>
      </Panel>

      <div className="col-span-12 xl:col-span-7 flex flex-col gap-4">
        <Panel title="Built-in strategies">
          <div className="space-y-2 text-xs">
            {Object.entries(st.data?.builtin ?? {}).map(([k, v]) => (
              <div key={k} className="flex items-start gap-3"><Badge color={k.startsWith("memory") ? "neon" : "zinc"}>{k}</Badge><span className="text-zinc-400">{v as string}</span></div>))}
          </div>
        </Panel>
        <Panel title="Saved strategies" subtitle="Stored locally in state/strategies/">
          {(st.data?.saved ?? []).length === 0 && <div className="text-xs text-zinc-500">None saved yet.</div>}
          <div className="space-y-2">
            {(st.data?.saved ?? []).map((s: Json) => (
              <div key={s.id} className="flex items-center justify-between rounded-md border border-white/5 bg-black/20 px-3 py-2 text-xs">
                <div><div className="text-white font-semibold">{s.name} {s.source === "natural_language" && <Badge color="volt">rule</Badge>}</div><div className="text-zinc-500">{s.description || "—"} · {s.overrides?.strategy?.name}{s.overrides?.data?.assets ? ` · ${s.overrides.data.assets.join(", ")}` : ""}</div></div>
                <div className="flex gap-2">
                  {s.overrides?.strategy?.name === "rules"
                    ? <Button variant="ghost" onClick={() => backtestSaved(s.id)} disabled={job && (job.status === "running" || job.status === "queued")}>Backtest</Button>
                    : <>
                      <Button variant="ghost" onClick={() => form && setForm(overridesToForm(s.overrides, form))}>Load</Button>
                      <Button variant="ghost" onClick={() => form && openInBacktest(overridesToForm(s.overrides, form))}>Backtest</Button>
                    </>}
                  <Button variant="ghost" onClick={() => del(s.id)}>Delete</Button>
                </div>
              </div>))}
          </div>
        </Panel>
        <Panel title="Natural-language strategy" right={<Badge color="volt">deterministic parser · no LLM</Badge>}
          subtitle="Describe a long-only entry rule; use ‘or’ for alternatives and ‘sell when …’ for a rule exit (AND binds tighter than OR). Every phrase used is shown with its meaning; unknown words block saving (nothing is guessed). Rules trade only if earlier signals of the same rule beat costs. Leverage, shorting, real money, sizing and risk limits are refused.">
          <textarea className="w-full h-20 text-xs" placeholder="e.g. Buy SOL and ETH when the price drops more than 1.5% in 30 minutes and volume is above 2x normal, or RSI is below 20; sell when RSI is above 55; hold for 1 hour with a 1% stop loss"
            value={nl} onChange={(e) => { setNl(e.target.value); setNlRes(null); }} />
          <div className="mt-2 flex gap-2"><Button variant="ghost" onClick={tryNl} disabled={!nl.trim()}>Interpret</Button></div>
          {nlRes && (
            <div className="mt-3 space-y-3 text-xs">
              {nlRes.description && <div className={`rounded-md border p-2 num ${nlRes.ok ? "border-neon/40 text-white" : "border-white/10 text-zinc-400"}`}>{nlRes.description}
                {nlRes.assets?.length > 0 && <span className="text-zinc-400"> · assets {nlRes.assets.join(", ")}</span>}
                {Object.keys(nlRes.exits ?? {}).length > 0 && <span className="text-zinc-400"> · {nlRes.exits.hold_bars ? `${nlRes.spec?.exit_any_of?.length ? "max hold" : "hold"} ${nlRes.exits.hold_bars * 5} min ` : ""}{nlRes.exits.stop_loss_bps ? `stop ${nlRes.exits.stop_loss_bps} bp ` : ""}{nlRes.exits.take_profit_bps ? `target ${nlRes.exits.take_profit_bps} bp` : ""}</span>}</div>}
              <ul className="space-y-1">{nlRes.understood.map((u: Json, i: number) => (
                <li key={i} className="flex gap-2 items-start"><Badge color="profit">understood</Badge><span className="text-zinc-300">“{u.text}” → {u.meaning}</span>
                  {u.assumption && <Badge color="amber">assumed: {u.assumption}</Badge>}</li>))}
                {nlRes.unrecognized.length > 0 && <li className="flex gap-2 items-start"><Badge color="loss">not understood</Badge><span className="text-zinc-300">{nlRes.unrecognized.join(", ")}</span></li>}
                {nlRes.refused.map((r: Json, i: number) => (
                  <li key={`r${i}`} className="flex gap-2 items-start"><Badge color="loss">refused</Badge><span className="text-zinc-300">“{r.text}”: {r.reason}</span></li>))}
              </ul>
              {nlRes.problems.map((p: string) => <div key={p} className="text-loss">{p}</div>)}
              {nlRes.ok && <div className="flex gap-2"><input placeholder="strategy name" value={nlName} onChange={(e) => setNlName(e.target.value)} />
                <Button onClick={saveNl} disabled={!nlName}>Save rule strategy</Button></div>}
            </div>)}
          {nlMsg && <div className="mt-2 text-xs text-profit">{nlMsg}</div>}
          {job && (
            <div className="mt-3 rounded-md border border-white/10 bg-black/30 p-2 text-xs">
              <div className="text-zinc-300">Backtest of <b>{job.sid}</b>: {job.status} {job.status !== "done" ? `${Math.round((job.progress ?? 0) * 100)}% ${job.message ?? ""}` : job.run_id}</div>
              {job.summary && ["dev", "val"].map((k) => { const m = job.summary.results[k]?.metrics; const rt = job.summary.results[k]?.baselines?.random_timing; return m && (
                <div key={k} className="num text-zinc-400">{k}: {m.total_trades} trades · net <span className={tone(m.net_pnl)}>{fmt.usd(m.net_pnl)}</span> · gross {fmt.usd(m.gross_pnl_before_costs)} · costs {fmt.usd(m.total_costs)} · rejected {m.rejected}{rt ? ` · beat ${rt.strategy_percentile}% of random timing` : ""}</div>); })}
              {job.summary && <div className="text-zinc-500 mt-1">Test split stays sealed. Appears in the comparison table below.</div>}
            </div>)}
          <div className="mt-2"><ErrorNote error={nlErr} /></div>
        </Panel>
      </div>

      <Panel className="col-span-12" title="Historical comparison" subtitle="Tick runs to compare their primary out-of-sample split side by side">
        <div className="overflow-auto max-h-96">
          <table className="w-full text-[11px] num">
            <thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left"><th></th><th className="py-1">Run</th><th>Data</th><th>Strategy</th><th>Split</th>
              <th className="text-right">Net P&L</th><th className="text-right">Return</th><th className="text-right">Trades</th><th className="text-right">Win</th><th className="text-right">PF</th><th className="text-right">Max DD</th><th>Note</th></tr></thead>
            <tbody>
              {(runs.data?.runs ?? []).map((r: Json) => (
                <tr key={r.run_id} className={`border-t border-white/5 ${cmp.includes(r.run_id) ? "bg-neon/10" : ""}`}>
                  <td><input type="checkbox" checked={cmp.includes(r.run_id)} onChange={(e) => setCmp(e.target.checked ? [...cmp, r.run_id] : cmp.filter((x) => x !== r.run_id))} /></td>
                  <td className="py-1 text-zinc-300">{r.run_id}</td>
                  <td><Badge color={r.kind === "HISTORICAL" ? "volt" : "amber"}>{r.kind}</Badge></td>
                  <td>{r.strategy}</td><td>{r.headline.primary_split}</td>
                  <td className={`text-right ${tone(r.headline.net_pnl)}`}>{fmt.usd(r.headline.net_pnl)}</td>
                  <td className={`text-right ${tone(r.headline.return_pct)}`}>{fmt.pct(r.headline.return_pct)}</td>
                  <td className="text-right">{r.headline.trades}</td><td className="text-right">{fmt.pct(r.headline.win_rate_pct, 1, false)}</td>
                  <td className="text-right">{fmt.num(r.headline.profit_factor)}</td><td className="text-right text-loss">{fmt.pct(r.headline.max_drawdown_pct)}</td>
                  <td className="text-zinc-500">{r.note}</td>
                </tr>))}
            </tbody>
          </table>
        </div>
        {compared.length > 1 && (
          <div className="mt-3 grid gap-2" style={{ gridTemplateColumns: `repeat(${compared.length}, minmax(0,1fr))` }}>
            {compared.map((r: Json) => (
              <div key={r.run_id} className="rounded-md border border-neon/30 bg-black/30 p-3 text-xs">
                <div className="text-white font-semibold mb-1">{r.strategy} <span className="text-zinc-500">{r.run_id.slice(-12)}</span></div>
                <div className={tone(r.headline.net_pnl)}>Net {fmt.usd(r.headline.net_pnl)} ({fmt.pct(r.headline.return_pct)})</div>
                <div className="text-zinc-400">{r.headline.trades} trades · win {fmt.pct(r.headline.win_rate_pct, 1, false)} · PF {fmt.num(r.headline.profit_factor)}</div>
                <div className="text-zinc-400">opportunities {fmt.int(r.headline.opportunities)} · rejected {fmt.int(r.headline.rejected)}</div>
              </div>))}
          </div>)}
      </Panel>
    </div>
  );
}
