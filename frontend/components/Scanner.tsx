"use client";
import { useState } from "react";
import { api, fmt, tone, useApi, type Json } from "@/lib/api";
import { Badge, Button, ClassBadge, ErrorNote, Panel, Provenance, Spark } from "./ui";

export default function Scanner() {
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
    <Panel title="Market scanner · RADAR"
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
