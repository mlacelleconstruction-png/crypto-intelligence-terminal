"use client";
import { useMemo } from "react";
import { SNAPSHOT, fmt, tone, useApi, type CitEvent, type Json } from "@/lib/api";
import { TimeChart } from "./charts";
import { ErrorNote, Panel, Provenance, Stat, StatusDot } from "./ui";
import { EventFeed } from "./NetworkView";

export default function Overview({ events, go }: { events: CitEvent[]; go: (tab: string) => void }) {
  const ov = useApi<Json>("/api/overview", [events.length], 0);
  const runId = ov.data?.latest_historical_run?.run_id;
  const run = useApi<Json>(runId ? `/api/backtests/${runId}` : null, [runId]);
  const split = run.data?.headline?.primary_split;
  const lines = useMemo(() => {
    const eq = run.data?.equity?.[split];
    if (!eq) return [];
    return [
      { name: `${run.data?.headline?.strategy ?? "Strategy"} equity`, color: "#a855f7", area: true, points: eq.strategy.map((r: number[]) => [r[0], r[1]]) },
      { name: "Buy & hold (equal wt)", color: "#38bdf8", width: 1, points: eq.buy_and_hold.map((r: number[]) => [r[0], r[1]]) },
    ];
  }, [run.data, split]);

  const d = ov.data;
  const sp = d?.simulated_portfolio;
  const h = d?.latest_historical_run?.headline;
  return (
    <div className="grid grid-cols-12 gap-4">
      <ErrorNote error={ov.error} />
      <Panel className="col-span-12" title="Global overview"
        subtitle="Portfolio figures here are from the latest historical backtest. The separate PAPER ledger (live public data, simulated fills) is in the Paper tab."
        right={<Provenance kind={d?.latest_historical_run?.kind} detail={d?.latest_historical_run && `run ${d.latest_historical_run.run_id}`} />}>
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-5">
          <Stat label="Simulated portfolio" value={fmt.usd(sp?.ending)} sub={sp ? `from ${fmt.usd(sp.starting, 0)} · ${h?.primary_split} split` : "no run yet"} />
          <Stat label="Simulated P&L" value={fmt.usd(sp?.net_pnl)} valueClass={tone(sp?.net_pnl)} sub={fmt.pct(sp?.return_pct)} />
          <Stat label="Active strategies" value={d?.active_strategies?.join(", ") ?? "—"} sub="research mode only" />
          <Stat label="Market scanner" value={d?.scanner?.status?.replace("_", " ") ?? "—"} sub={d?.scanner?.dataset_fetched_at_utc ? `data ${d.scanner.dataset_fetched_at_utc}` : ""} />
          <Stat label="System activity" value={`${events.length} events`} sub={`${d?.jobs_running ?? 0} jobs running · ${d?.runs ?? 0} runs`} />
          <Stat label="Evaluated patterns" value={fmt.int(d?.total_evaluated_queries)} sub={`${fmt.int(d?.total_opportunities_latest)} MATCH opportunities (latest)`} />
        </div>
      </Panel>

      <Panel className="col-span-12 xl:col-span-8" title="Latest backtest equity"
        subtitle={h ? `${h.strategy} · ${h.trades} trades · win ${fmt.pct(h.win_rate_pct, 1, false)} · PF ${fmt.num(h.profit_factor)} · max DD ${fmt.pct(h.max_drawdown_pct)}` : "run a backtest"}
        right={<button className="text-[11px] text-neon hover:underline" onClick={() => go("backtest")}>open terminal →</button>}>
        {lines.length ? <TimeChart lines={lines} height={280} /> : <div className="text-sm text-zinc-500">{SNAPSHOT && !run.data ? "Loading snapshot data…" : "No historical backtest yet."}</div>}
      </Panel>

      <Panel className="col-span-12 xl:col-span-4" title="Engine status" subtitle="Honest implementation status">
        <div className="space-y-2">
          {d?.engines?.map((e: Json) => (
            <div key={e.id} className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2"><StatusDot status={e.status} /> {e.name}</span>
              <span className="text-[10px] tracking-widest text-zinc-500">{e.status.replace("_", " ")}</span>
            </div>
          ))}
        </div>
        <div className="mt-4 rounded-md border border-white/5 bg-black/30 p-3 text-[11px] text-zinc-400 space-y-1">
          <div>Mode: <span className="text-volt">{d?.mode}</span></div>
          <div>Paper trading: <span className="text-zinc-300">{d?.paper_trading?.status}</span></div>
          <div>Emergency stop: <span className={d?.emergency_stop ? "text-loss" : "text-profit"}>{d?.emergency_stop ? "ENGAGED" : "released"}</span></div>
        </div>
      </Panel>

      <Panel className="col-span-12" title="System activity" subtitle="Live feed of backend events (WebSocket)">
        <EventFeed events={events} max={14} />
      </Panel>
    </div>
  );
}
