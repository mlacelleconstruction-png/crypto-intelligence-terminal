"use client";
import { useState } from "react";
import { api, fmt, useApi, type Json } from "@/lib/api";
import { Badge, Button, ErrorNote, Panel } from "./ui";

const LEVEL: Record<string, "profit" | "zinc" | "volt" | "amber" | "loss"> = {
  OK: "profit", INFO: "zinc", ACTION: "volt", WARN: "amber", ALERT: "loss",
};

const SKILL_HELP: Record<string, string> = {
  "review-study": "Critique one study's protocol and results; flag weaknesses and over-claims.",
  "propose-study": "Draft a pre-registration for the next study, from what has been learned so far.",
  "audit-protocol": "Check a protocol before it is committed: leakage, multiple testing, degenerate measures.",
  "research-review": "Weekly review: agent findings, paper ledger, open studies, what to do next.",
};

function Draft({ name, onClose }: { name: string; onClose: () => void }) {
  const d = useApi<Json>(`/api/agents/drafts/${encodeURIComponent(name)}`, [name]);
  return (
    <Panel title={name} subtitle="AI-written draft (Claude Code) · a suggestion, not a result · never read by strategies or GUARDIAN"
      right={<Button variant="ghost" onClick={onClose}>Close</Button>} className="mt-4">
      <ErrorNote error={d.error} />
      <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-[12px] leading-relaxed text-zinc-300">{d.data?.markdown ?? "loading…"}</pre>
    </Panel>
  );
}

export default function AgentsView() {
  const [nonce, setNonce] = useState(0);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const a = useApi<Json>(`/api/agents${nonce ? "?refresh=true" : ""}`, [nonce], 60000);
  const refresh = async () => {
    setBusy(true);
    try { await api("/api/agents?refresh=true"); setNonce((n) => n + 1); } finally { setBusy(false); }
  };
  const r = a.data;
  return (
    <div className="space-y-4">
      <Panel title="Rule-based agents"
        subtitle={r ? `Deterministic watchers · run every 15 min by the paper loop · last run ${fmt.time(r.generated_ms)} · they report, they never act` : "loading…"}
        right={<div className="flex items-center gap-2">{r && <Badge color={LEVEL[r.level]}>{r.level.toLowerCase()}</Badge>}
          <Button onClick={refresh} disabled={busy}>{busy ? "Running…" : "Run now"}</Button></div>}>
        <ErrorNote error={a.error} />
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {(r?.agents ?? []).map((ag: Json) => (
            <div key={ag.id} className="rounded-lg border border-white/5 bg-black/20 p-3">
              <div className="flex items-center justify-between mb-2">
                <div className="text-[11px] font-semibold tracking-[0.18em] text-zinc-200">{ag.name}</div>
                <Badge color={LEVEL[ag.level]}>{ag.level.toLowerCase()}</Badge>
              </div>
              <ul className="space-y-2">
                {ag.findings.map((f: Json, i: number) => (
                  <li key={i} className="text-xs">
                    <div className="flex items-start gap-2">
                      <span className="mt-[1px]"><Badge color={LEVEL[f.level]}>{f.level.toLowerCase()}</Badge></span>
                      <div><div className="text-zinc-200">{f.title}</div>{f.detail && <div className="text-zinc-500">{f.detail}</div>}</div>
                    </div>
                  </li>))}
              </ul>
            </div>))}
        </div>
      </Panel>

      <Panel title="AI research drafts" subtitle="Written by Claude Code research skills on your existing Claude plan · suggestions only, clearly labelled, never on the decision path">
        {(r?.drafts ?? []).length === 0 ? (
          <div className="text-xs text-zinc-500">No drafts yet. In Claude Code, run one of the skills below; drafts are saved to reports/agents/ai/.</div>
        ) : (
          <table className="w-full text-xs">
            <thead className="text-zinc-500"><tr className="text-left"><th className="py-1">Draft</th><th>File</th><th className="text-right">Written</th></tr></thead>
            <tbody>{r.drafts.map((d: Json) => (
              <tr key={d.name} className="border-t border-white/5 cursor-pointer hover:bg-white/5" onClick={() => setOpen(d.name)}>
                <td className="py-1 text-zinc-200">{d.title}</td><td className="text-zinc-500 num">{d.name}</td>
                <td className="text-right text-zinc-400 num">{fmt.time(d.modified_ms)}</td></tr>))}</tbody>
          </table>)}
        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-2">
          {(r?.skills ?? []).map((s: string) => (
            <div key={s} className="rounded border border-white/5 px-3 py-2 text-xs">
              <span className="num text-neon">/{s}</span> <span className="text-zinc-500">— {SKILL_HELP[s] ?? ""}</span>
            </div>))}
        </div>
        {open && <Draft name={open} onClose={() => setOpen(null)} />}
      </Panel>
    </div>
  );
}
