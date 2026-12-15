"use client";
import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { motion } from "framer-motion";
import { useMemo, useState } from "react";
import { SNAPSHOT, fmt, useApi, type CitEvent, type Json } from "@/lib/api";
import { Badge, Panel, Provenance, StatusDot } from "./ui";

const LAYOUT: Record<string, [number, number]> = {
  radar: [0, 160], momentum: [230, 20], memory: [230, 160], order_flow: [230, 300], liquidity: [230, 440],
  strategy_lab: [480, 160], guardian: [720, 260], evolve: [960, 260],
};
const ENGINE_KEY: Record<string, string> = {
  MEMORY: "memory", GUARDIAN: "guardian", STRATEGY_LAB: "strategy_lab", RADAR: "radar", LIQUIDITY: "liquidity",
  MOMENTUM: "momentum", ORDER_FLOW: "order_flow", EVOLVE: "evolve",
};

export function EventFeed({ events, max = 30, filter }: { events: CitEvent[]; max?: number; filter?: string }) {
  const list = events.filter((e) => !filter || ENGINE_KEY[e.engine] === filter).slice(-max).reverse();
  if (!list.length) return <div className="text-xs text-zinc-500">{SNAPSHOT ? "Loading snapshot events…" : "No events yet. Run a backtest or refresh data to generate activity."}</div>;
  return (
    <div className="space-y-1 font-mono text-[11px]">
      {list.map((e) => (
        <motion.div key={e.seq} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} className="flex gap-3">
          <span className="text-zinc-600 shrink-0">{fmt.clock(e.ts * 1000)}</span>
          <span className="text-neon shrink-0 w-24">{e.engine}</span>
          <span className={e.kind === "error" ? "text-loss" : "text-zinc-300"}>{e.message}</span>
        </motion.div>
      ))}
    </div>
  );
}

export default function NetworkView({ events }: { events: CitEvent[] }) {
  const eng = useApi<Json>("/api/engines");
  const runs = useApi<Json>("/api/backtests");
  const runId = runs.data?.runs?.find((r: Json) => r.kind === "HISTORICAL")?.run_id;
  const dec = useApi<Json>(runId ? `/api/backtests/${runId}/decisions?split=val&limit=80` : null, [runId]);
  const [sel, setSel] = useState<string>("memory");

  const now = Date.now() / 1000;
  const activeKeys = useMemo(() => {
    const s = new Set<string>();
    if (SNAPSHOT) return s; // frozen data: nothing is active, and build time != view time
    events.filter((e) => now - e.ts < 30).forEach((e) => ENGINE_KEY[e.engine] && s.add(ENGINE_KEY[e.engine]));
    return s;
  }, [events, now]);

  const nodes: Node[] = useMemo(() => (eng.data?.engines ?? []).map((e: Json) => {
    const active = activeKeys.has(e.id);
    const col = e.status === "OPERATIONAL" ? "#10b981" : e.status === "PARTIAL" ? "#f59e0b" : "#52525b";
    return {
      id: e.id, position: { x: LAYOUT[e.id]?.[0] ?? 0, y: LAYOUT[e.id]?.[1] ?? 0 },
      data: { label: (
        <div className="text-left">
          <div className="flex items-center gap-2 text-[12px] font-semibold tracking-widest text-white"><StatusDot status={e.status} />{e.name}</div>
          <div className="text-[9px] tracking-widest mt-0.5" style={{ color: col }}>{e.status.replace("_", " ")}{active ? " · ACTIVE" : ""}</div>
        </div>) },
      style: {
        background: sel === e.id ? "rgba(168,85,247,0.18)" : "rgba(16,16,25,0.95)", color: "#ddd", width: 170,
        border: `1px solid ${active ? "#e040fb" : sel === e.id ? "#a855f7" : "#2a2a40"}`, borderRadius: 10, padding: 10,
        boxShadow: active ? "0 0 22px -2px #e040fb" : e.status === "OPERATIONAL" ? "0 0 14px -6px #10b981" : "none",
        opacity: e.status === "NOT_IMPLEMENTED" ? 0.55 : 1,
      },
    };
  }), [eng.data, activeKeys, sel]);

  const edges: Edge[] = useMemo(() => (eng.data?.edges ?? []).map((ed: Json) => {
    const live = activeKeys.has(ed.source) || activeKeys.has(ed.target);
    return { id: `${ed.source}-${ed.target}`, source: ed.source, target: ed.target, animated: live,
      style: { stroke: live ? "#e040fb" : "#3b3b5c", strokeWidth: live ? 2 : 1 } };
  }), [eng.data, activeKeys]);

  const selected = eng.data?.engines?.find((e: Json) => e.id === sel);
  return (
    <div className="grid grid-cols-12 gap-4">
      <Panel className="col-span-12 xl:col-span-8" title="Intelligence network"
        subtitle="Node glow / animated links = an engine emitted a real backend event in the last 30 s. Grey = not implemented.">
        <div style={{ height: 540 }} className="rounded-lg grid-bg">
          <ReactFlow nodes={nodes} edges={edges} fitView onNodeClick={(_, n) => setSel(n.id)} proOptions={{ hideAttribution: true }}
            nodesDraggable panOnScroll={false} minZoom={0.4}>
            <Background color="#1f1f30" gap={24} />
          </ReactFlow>
        </div>
      </Panel>
      <Panel className="col-span-12 xl:col-span-4" title={selected?.name ?? "Engine"} subtitle={selected?.role}>
        {selected && (
          <div className="space-y-3 text-xs">
            <Badge color={selected.status === "OPERATIONAL" ? "profit" : selected.status === "PARTIAL" ? "amber" : "zinc"}>{selected.status}</Badge>
            <div><div className="label mb-1">Implemented</div><div className="text-zinc-300">{selected.implemented}</div></div>
            <div><div className="label mb-1">Missing / planned</div><div className="text-zinc-400">{selected.missing}</div></div>
            <div><div className="label mb-1">Recent events</div><EventFeed events={events} filter={sel} max={10} /></div>
          </div>
        )}
      </Panel>
      <Panel className="col-span-12" title="Decision history" subtitle={runId ? `Last decisions of the validation split · run ${runId}` : "no run"}
        right={<Provenance kind={runs.data?.runs?.[0]?.kind} />}>
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-[11px] num">
            <thead className="text-zinc-500 sticky top-0 bg-coal"><tr className="text-left">
              <th className="py-1">Time (UTC)</th><th>Asset</th><th>Dir</th><th>E[r]</th><th>Status</th><th>By</th><th>Reasons</th></tr></thead>
            <tbody>
              {(dec.data?.decisions ?? []).slice().reverse().map((d: Json, i: number) => (
                <tr key={i} className="border-t border-white/5">
                  <td className="py-1 text-zinc-400">{fmt.time(d.ts)}</td><td>{d.asset}</td>
                  <td className={d.direction > 0 ? "text-profit" : "text-loss"}>{d.direction > 0 ? "LONG" : "SHORT"}</td>
                  <td>{fmt.bps(d.exp_ret * 1e4)}</td>
                  <td className={d.status === "ACCEPTED" ? "text-profit" : "text-loss"}>{d.status}</td>
                  <td className="text-zinc-400">{d.source || "—"}</td><td className="text-zinc-400">{d.reasons || "—"}</td>
                </tr>))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
