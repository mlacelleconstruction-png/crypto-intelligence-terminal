"use client";
import { useState } from "react";
import { SNAPSHOT, api, fmt, tone, useApi, type Json } from "@/lib/api";
import { Badge, Button, ClassBadge, ErrorNote, Panel, Provenance, Spark, Stat } from "./ui";

const FLAG_COLOR: Record<string, "loss" | "amber" | "volt" | "zinc"> = {
  STALE_DATA: "loss", THIN_BOOK: "loss", BOOK_STALE: "amber", VOL_SPIKE: "amber", VOLUME_SURGE: "volt",
  EXTREME_FUNDING: "amber", WIDE_BASIS: "amber",
};
const DRIVER: Record<string, string> = { trend: "4h trend", flow: "taker flow", volatility: "volatility", volume: "volume" };

function RadarLive() {
  const rd = useApi<Json>("/api/radar", [], 20000);
  const d = rd.data;
  if (!d) return <ErrorNote error={rd.error} />;
  if (!d.live) return (
    <Panel title="RADAR · live" subtitle={d.reason} right={<Badge color="zinc">offline</Badge>}>
      <div className="text-xs text-zinc-500">The stored-dataset scanner below is shown instead.</div>
    </Panel>);
  const rows: Json[] = d.rows ?? [];
  const byActivity = [...rows].sort((a, b) => a.activity_rank - b.activity_rank);
  const measured = d.measured_cost_assets ?? 0;
  return (
    <>
      <Panel title="RADAR · live multi-asset scan"
        subtitle={`${SNAPSHOT ? "Frozen at snapshot time: " : ""}Completed 5m bar ${fmt.time(d.bar_ts + 300000)}, scanned ${d.age_minutes.toFixed(1)} min ${SNAPSHOT ? "before the snapshot" : "ago"}. Updated every bar by the paper loop. Read-only: RADAR never trades; GUARDIAN rules every strategy candidate.`}
        right={<Provenance kind="LIVE PUBLIC DATA" />}>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-5">
          <Stat label="Tradeable now" value={d.tradeable?.length ? d.tradeable.join(", ") : "none"} valueClass={d.tradeable?.length ? "text-profit" : ""}
            sub="MATCH + edge after measured costs > 0 + healthy data" />
          <Stat label="Costs measured" value={`${measured} / ${rows.length}`} sub="fresh $1k order-book cost; others use the 3 bp assumption" />
          <Stat label="Best edge after costs" value={fmt.bps(rows[0]?.edge_after_costs_bps)} valueClass={tone(rows[0]?.edge_after_costs_bps)} sub={rows[0]?.asset ?? ""} />
          <Stat label="Most unusual" value={byActivity[0]?.activity != null ? byActivity[0].asset : "—"}
            sub={byActivity[0]?.activity != null ? `${DRIVER[byActivity[0].activity_driver] ?? ""} at the ${fmt.num(byActivity[0].activity_pct[byActivity[0].activity_driver] * 100, 0)}th pct of its history` : "needs ≥ 1 day of history"} />
        </div>
      </Panel>

      <Panel title="Opportunity · expected edge after measured costs"
        subtitle="Only MEMORY produces an expected return. Edge = calibrated E[30m] in the signal's direction − round trip (2 × (10 bp fee + measured $1k cost per side)). Tradeable rows rank first.">
        <div className="overflow-auto"><table className="w-full text-xs num whitespace-nowrap [&_td]:px-2 [&_th]:px-2">
          <thead className="text-zinc-500"><tr className="text-left"><th className="py-2">#</th><th>Asset</th><th className="text-right">Price</th><th className="text-right">30m</th><th className="text-right">24h</th>
            <th className="pl-4">Last 8h</th><th>MEMORY</th><th className="text-right">E[30m]</th><th className="text-right">Round trip</th><th className="text-right">Edge after costs</th><th>Why not tradeable</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.asset} className="border-t border-white/5 hover:bg-neon/5">
              <td className="py-2 text-zinc-500">{r.opportunity_rank}</td>
              <td className="font-semibold text-white">{r.asset}</td>
              <td className="text-right">{fmt.price(r.price)}</td>
              <td className={`text-right ${tone(r.change_30m_pct)}`}>{fmt.pct(r.change_30m_pct)}</td>
              <td className={`text-right ${tone(r.change_24h_pct)}`}>{fmt.pct(r.change_24h_pct)}</td>
              <td className="pl-4">{r.spark?.length ? <Spark values={r.spark} /> : null}</td>
              <td><ClassBadge cls={r.memory_class} /> {r.memory_direction ? <span className={r.memory_direction > 0 ? "text-profit" : "text-loss"}>{r.memory_direction > 0 ? "↑" : "↓"}</span> : null}</td>
              <td className={`text-right ${tone(r.expected_ret_bps)}`} title={r.expected_ret_source ?? ""}>{fmt.bps(r.expected_ret_bps, 2)}</td>
              <td className="text-right" title={r.cost_source}>{fmt.num(r.round_trip_bps, 1)} bp{r.cost_source === "ASSUMED" ? "*" : ""}</td>
              <td className={`text-right ${tone(r.edge_after_costs_bps)}`}>{r.edge_after_costs_bps == null ? "—" : fmt.bps(r.edge_after_costs_bps, 1)}</td>
              <td className="text-zinc-400">{r.tradeable ? <Badge color="profit">tradeable</Badge> : r.not_tradeable_because.map((x: string) => x.replace(/_/g, " ")).join(" · ")}</td>
            </tr>))}</tbody></table></div>
        <div className="mt-2 text-[11px] text-zinc-500">* assumed cost (no fresh order book). Studies 002–007: no candle-based signal has cleared taker costs.</div>
      </Panel>

      <Panel title="Activity · how unusual each asset is right now"
        subtitle="Per feature: percentile of the current value among the same asset's earlier bars in the live window (30–60 days). Activity = how rarely an ordinary bar is this extreme on its most extreme feature (~50% is ordinary). Descriptive, NOT a forecast: studies 004 and 007 found these features carry ~1 bp, far below costs.">
        <div className="overflow-auto"><table className="w-full text-xs num whitespace-nowrap [&_td]:px-2 [&_th]:px-2">
          <thead className="text-zinc-500"><tr className="text-left"><th className="py-2">#</th><th>Asset</th><th className="text-right">Activity</th><th>Driver</th>
            <th className="text-right">4h trend z</th><th className="text-right">Volatility ×</th><th className="text-right">Volume ×</th><th className="text-right">Taker flow z</th>
            <th className="text-right">Book imb.</th><th className="text-right">Spread</th><th className="text-right">Funding 8h</th><th className="text-right">Basis</th><th>Flags</th></tr></thead>
          <tbody>{byActivity.map((r) => (
            <tr key={r.asset} className="border-t border-white/5 hover:bg-neon/5">
              <td className="py-2 text-zinc-500">{r.activity_rank}</td>
              <td className="font-semibold text-white">{r.asset}</td>
              <td className="text-right">{r.activity == null ? "—" : `${fmt.num(r.activity * 100, 0)}%`}</td>
              <td className="text-zinc-400">{r.activity_driver ? `${DRIVER[r.activity_driver]} (${fmt.num(r.activity_pct[r.activity_driver] * 100, 0)}th pct)` : "—"}</td>
              <td className={`text-right ${tone(r.trend_z)}`}>{fmt.num(r.trend_z, 2)}</td>
              <td className="text-right">{fmt.num(r.volatility_rx, 2)}</td>
              <td className="text-right">{fmt.num(r.volume_vx, 2)}</td>
              <td className={`text-right ${tone(r.taker_flow_z)}`}>{fmt.num(r.taker_flow_z, 2)}</td>
              <td className={`text-right ${tone(r.imbalance_10bp)}`}>{fmt.num(r.imbalance_10bp, 2)}</td>
              <td className="text-right">{r.spread_bps == null ? "—" : `${fmt.num(r.spread_bps, 2)} bp`}</td>
              <td className={`text-right ${tone(r.funding_rate)}`}>{r.funding_rate == null ? "—" : fmt.pct(r.funding_rate * 100, 4)}</td>
              <td className={`text-right ${tone(r.basis_bps)}`}>{r.basis_bps == null ? "—" : fmt.bps(r.basis_bps)}</td>
              <td className="space-x-1">{r.flags.map((f: string) => <Badge key={f} color={FLAG_COLOR[f] ?? "zinc"}>{f.replace(/_/g, " ").toLowerCase()}</Badge>)}</td>
            </tr>))}</tbody></table></div>
      </Panel>
    </>
  );
}

export default function Scanner() {
  return <div className="flex flex-col gap-4"><RadarLive /><StoredScanner /></div>;
}

function StoredScanner() {
  const sc = useApi<Json>("/api/scanner");
  const [job, setJob] = useState<Json>(null);
  const [err, setErr] = useState<string | null>(null);
  const d = sc.data;

  async function refresh() {
    setErr(null);
    try {
      let j = await api("/api/data/refresh", { method: "POST" });
      setJob(j);
      while (j.status === "queued" || j.status === "running") {
        await new Promise((r) => setTimeout(r, 1500));
        j = await api(`/api/jobs/${j.job_id}`);
        setJob(j);
      }
      if (j.status === "error") setErr(j.message);
      sc.reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <Panel title="Stored-dataset scanner (historical candles)"
      subtitle={d ? `Snapshot of the stored dataset as of ${fmt.time(d.as_of_ts + 300000)} (${d.age_minutes.toFixed(0)} min old). Ranked by MEMORY edge after ${d.round_trip_cost_bps} bp round-trip costs. Not a live feed.` : ""}
      right={<div className="flex items-center gap-2">
        {d?.stale && <Badge color="amber">stale</Badge>}
        <Provenance kind={d?.kind} />
        <Button variant="ghost" onClick={refresh} disabled={job && (job.status === "running" || job.status === "queued")}>
          {job && (job.status === "running" || job.status === "queued") ? `refreshing… ${job.message ?? ""}` : "Refresh public data"}
        </Button>
      </div>}>
      <ErrorNote error={sc.error || err} />
      <div className="overflow-auto">
        <table className="w-full text-xs num whitespace-nowrap [&_td]:px-2 [&_th]:px-2">
          <thead className="text-zinc-500"><tr className="text-left">
            <th className="py-2">Rank</th><th>Asset</th><th className="text-right">Price</th><th className="text-right">30m</th><th className="text-right">1h</th>
            <th className="text-right">24h</th><th className="text-right">24h volume (USDT)</th><th className="text-right">30m volume</th>
            <th className="text-right">24h volatility</th><th className="pl-4">Last 8h</th><th>MEMORY</th><th className="text-right">P(up)</th>
            <th className="text-right">E[30m]</th><th className="text-right">Edge after costs</th></tr></thead>
          <tbody>
            {(d?.rows ?? []).map((r: Json) => (
              <tr key={r.asset} className="border-t border-white/5 hover:bg-neon/5">
                <td className="py-2 text-zinc-500">{r.rank}</td>
                <td className="font-semibold text-white">{r.asset}<span className="text-zinc-600">/USDT</span></td>
                <td className="text-right">{fmt.price(r.price)}</td>
                <td className={`text-right ${tone(r.change_30m_pct)}`}>{fmt.pct(r.change_30m_pct)}</td>
                <td className={`text-right ${tone(r.change_1h_pct)}`}>{fmt.pct(r.change_1h_pct)}</td>
                <td className={`text-right ${tone(r.change_24h_pct)}`}>{fmt.pct(r.change_24h_pct)}</td>
                <td className="text-right">{fmt.usd(r.quote_volume_24h, 0)}</td>
                <td className="text-right text-zinc-400">{fmt.usd(r.quote_volume_30m, 0)}</td>
                <td className="text-right">{fmt.pct(r.volatility_24h_pct, 2, false)}</td>
                <td className="pl-4"><Spark values={r.spark} /></td>
                <td><ClassBadge cls={r.memory_class} /> {r.memory_direction ? <span className={r.memory_direction > 0 ? "text-profit" : "text-loss"}>{r.memory_direction > 0 ? "↑" : "↓"}</span> : null}</td>
                <td className="text-right">{fmt.pct((r.memory_p_up ?? 0) * 100, 1, false)}</td>
                <td className={`text-right ${tone(r.memory_exp_ret_bps)}`}>{fmt.bps(r.memory_exp_ret_bps)}</td>
                <td className={`text-right ${tone(r.edge_after_costs_bps)}`}>{r.edge_after_costs_bps == null ? "no signal" : fmt.bps(r.edge_after_costs_bps)}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 text-[11px] text-zinc-500">{d?.liquidity_note}</div>
    </Panel>
  );
}
