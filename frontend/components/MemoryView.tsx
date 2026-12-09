"use client";
import { useMemo, useState } from "react";
import { fmt, useApi, type Json } from "@/lib/api";
import { PlotlyView } from "./charts";
import { ClassBadge, ErrorNote, Panel, Provenance, Stat } from "./ui";

export default function MemoryView({ assets }: { assets: string[] }) {
  const [asset, setAsset] = useState(assets[0] ?? "BTC");
  const [at, setAt] = useState("");
  const tsParam = at ? `&ts=${Date.parse(at + "Z")}` : "";
  const snap = useApi<Json>(`/api/memory/snapshot?asset=${asset}${tsParam}`, [asset, at]);
  const s = snap.data;
  const st = s?.stats;
  const th = s?.thresholds;
  const pj = s?.projection;

  const plot = useMemo(() => {
    if (!pj) return null;
    const cloud = pj.cloud.xyz as number[][];
    const fr = pj.cloud.forward_return as number[];
    const up = cloud.filter((_, i) => fr[i] > 0), dn = cloud.filter((_, i) => fr[i] <= 0);
    const col = (pts: number[][], k: number) => pts.map((p) => p[k]);
    const nb = pj.neighbours as number[][];
    const weights = (s.neighbours as Json[]).map((n) => n.weight);
    const wmax = Math.max(...weights, 1e-9);
    return [
      { type: "scatter3d", mode: "markers", name: "Memory: 30m later UP", x: col(up, 0), y: col(up, 1), z: col(up, 2),
        marker: { size: 1.6, color: "#10b981", opacity: 0.35 }, hoverinfo: "skip" },
      { type: "scatter3d", mode: "markers", name: "Memory: 30m later DOWN", x: col(dn, 0), y: col(dn, 1), z: col(dn, 2),
        marker: { size: 1.6, color: "#f43f5e", opacity: 0.35 }, hoverinfo: "skip" },
      { type: "scatter3d", mode: "markers", name: `${nb.length} nearest neighbours`, x: col(nb, 0), y: col(nb, 1), z: col(nb, 2),
        marker: { size: weights.map((w: number) => 4 + 6 * (w / wmax)), color: "#e040fb", line: { color: "#fff", width: 0.5 }, opacity: 0.95 },
        text: (s.neighbours as Json[]).map((n) => `${n.asset} ${fmt.time(n.ts)}<br>d=${n.distance.toFixed(3)} w=${n.weight.toFixed(3)}<br>fwd ${(n.forward_return * 1e4).toFixed(1)} bp`),
        hoverinfo: "text" },
      { type: "scatter3d", mode: "markers", name: "Current vector", x: [pj.query[0]], y: [pj.query[1]], z: [pj.query[2]],
        marker: { size: 11, color: "#38bdf8", symbol: "diamond", line: { color: "#fff", width: 1 } } },
    ];
  }, [pj, s]);
  const ev = pj?.explained_variance_pct ?? [0, 0, 0];
  const axis = (t: string) => ({ title: { text: t }, gridcolor: "#1f1f30", zerolinecolor: "#2a2a40", backgroundcolor: "rgba(0,0,0,0)", showbackground: true });
  const layout = useMemo(() => ({ scene: { xaxis: axis(`PC1 ${ev[0]}%`), yaxis: axis(`PC2 ${ev[1]}%`), zaxis: axis(`PC3 ${ev[2]}%`),
    camera: { eye: { x: 1.5, y: 1.4, z: 0.9 } } } }), [ev[0], ev[1], ev[2]]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="grid grid-cols-12 gap-4">
      <Panel className="col-span-12" title="MEMORY · weighted K-nearest-neighbour pattern recognition"
        subtitle="Six 5-minute returns (normalised by trailing volatility) compared with every memory whose 30-minute outcome was already known."
        right={<div className="flex items-center gap-2">
          <select value={asset} onChange={(e) => setAsset(e.target.value)}>{assets.map((a) => <option key={a}>{a}</option>)}</select>
          <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} title="Query time (UTC). Empty = latest candle." />
          <Provenance kind={s?.kind} detail={s?.query && fmt.time(s.query.ts)} />
        </div>}>
        <ErrorNote error={snap.error} />
        {st && (
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-5 items-end">
            <div><div className="label">Classification</div><div className="mt-1 scale-125 origin-left"><ClassBadge cls={st.cls} /></div></div>
            <Stat label="Weighted P(up)" value={fmt.pct(st.p_up * 100, 1, false)} valueClass="text-profit" />
            <Stat label="Weighted P(down)" value={fmt.pct(st.p_down * 100, 1, false)} valueClass="text-loss" />
            <Stat label="Expected 30m move" value={fmt.bps(st.exp_ret * 1e4, 2)} valueClass={st.exp_ret > 0 ? "text-profit" : "text-loss"} sub={`costs ≈ 26 bp round trip`} />
            <Stat label="Mean neighbour distance" value={fmt.num(st.mean_dist, 3)} sub={`novelty limit ${th?.novelty_threshold}`} valueClass={st.mean_dist > th?.novelty_threshold ? "text-volt" : ""} />
            <Stat label="Agreement |P−0.5|" value={fmt.num(Math.abs(st.dir_score), 3)} sub={`MATCH needs ≥ ${th?.agreement_threshold}`} />
            <Stat label="Effective sample" value={fmt.num(st.n_eff, 1)} sub={`cluster-adjusted ${fmt.num(st.n_eff_cluster, 1)}`} />
            <Stat label="Eligible memories" value={fmt.int(s.bank_size)} sub={`k=${th?.k} · h=${th?.bandwidth} · embargo ${th?.embargo_bars} bars`} />
          </div>
        )}
      </Panel>

      <Panel className="col-span-12 xl:col-span-8" title="Historical memory cloud (3D)"
        subtitle={pj ? `${pj.method}. Explained variance ${ev.join(" / ")}%. ${pj.fitted_on}. Distances are computed in the full 6-D space, not in this projection.` : ""}>
        {plot ? <PlotlyView data={plot} layout={layout} height={520} /> : <div className="text-sm text-zinc-500">loading…</div>}
      </Panel>

      <div className="col-span-12 xl:col-span-4 flex flex-col gap-4">
        <Panel title="Current feature vector" subtitle="z-scores of the last six 5m returns (oldest → newest)">
          <div className="flex items-end gap-2 h-28">
            {(s?.query?.vector ?? []).map((v: number, i: number) => (
              <div key={i} className="flex-1 flex flex-col items-center justify-end h-full">
                <div className="w-full flex-1 grid grid-rows-2">
                  <div className="flex items-end justify-center">
                    {v >= 0 && <div className="w-4/5 rounded-t-sm bg-profit/80" style={{ height: `${Math.min(v / 4, 1) * 100}%` }} />}
                  </div>
                  <div className="flex items-start justify-center border-t border-white/15">
                    {v < 0 && <div className="w-4/5 rounded-b-sm bg-loss/80" style={{ height: `${Math.min(-v / 4, 1) * 100}%` }} />}
                  </div>
                </div>
                <div className="num text-[10px] text-zinc-400 mt-1">{v.toFixed(2)}</div>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="How to read MATCH / SPLIT / NOVEL">
          <ul className="text-xs text-zinc-400 space-y-2">
            <li><ClassBadge cls="MATCH" /> neighbours are close (mean d ≤ {th?.novelty_threshold}) and agree on direction by at least {th?.agreement_threshold} away from 50%.</li>
            <li><ClassBadge cls="SPLIT" /> neighbours are close but disagree — no directional view.</li>
            <li><ClassBadge cls="NOVEL" /> the pattern is unlike stored history — memory is not trusted.</li>
            <li className="text-amber/80">Thresholds are experimental parameters, not proven trading rules.</li>
          </ul>
        </Panel>
      </div>

      <Panel className="col-span-12" title="Historical neighbour outcomes" subtitle="The 40 memories behind the current estimate, closest first">
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-[11px] num">
            <thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left"><th className="py-1">#</th><th>Asset</th><th>Pattern end (UTC)</th><th>Distance</th><th>Weight</th><th>30m outcome</th><th>Vector</th></tr></thead>
            <tbody>
              {(s?.neighbours ?? []).map((n: Json, i: number) => (
                <tr key={i} className="border-t border-white/5">
                  <td className="py-1 text-zinc-500">{i + 1}</td><td>{n.asset}</td><td className="text-zinc-400">{fmt.time(n.ts)}</td>
                  <td>{n.distance.toFixed(3)}</td><td>{n.weight.toFixed(3)}</td>
                  <td className={n.forward_return > 0 ? "text-profit" : "text-loss"}>{fmt.bps(n.forward_return * 1e4)}</td>
                  <td className="text-zinc-500">[{n.vector.map((x: number) => x.toFixed(2)).join(", ")}]</td>
                </tr>))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
