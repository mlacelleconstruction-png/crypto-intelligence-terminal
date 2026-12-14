"use client";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import AgentsView from "@/components/AgentsView";
import BacktestTerminal, { type BacktestForm } from "@/components/BacktestTerminal";
import EvolveView from "@/components/EvolveView";
import MemoryView from "@/components/MemoryView";
import NetworkView from "@/components/NetworkView";
import NeuralBackground from "@/components/NeuralBackground";
import Overview from "@/components/Overview";
import PaperView from "@/components/PaperView";
import ResearchView from "@/components/ResearchView";
import RiskTerminal from "@/components/RiskTerminal";
import Scanner from "@/components/Scanner";
import StrategyLab from "@/components/StrategyLab";
import { Badge } from "@/components/ui";
import { SNAPSHOT, useApi, useEvents, type Json } from "@/lib/api";

const TABS = [
  { id: "overview", label: "Overview", icon: "◈" },
  { id: "memory", label: "Memory", icon: "◎" },
  { id: "scanner", label: "Radar", icon: "≋" },
  { id: "network", label: "Intelligence", icon: "⟁" },
  { id: "backtest", label: "Backtest", icon: "▤" },
  { id: "lab", label: "Strategy Lab", icon: "⚗" },
  { id: "research", label: "Research", icon: "∑" },
  { id: "evolve", label: "Evolve", icon: "⟳" },
  { id: "agents", label: "Agents", icon: "✦" },
  { id: "paper", label: "Paper", icon: "◷" },
  { id: "risk", label: "Risk", icon: "⛨" },
];

export default function Home() {
  const [tab, setTab] = useState("overview");
  const [btForm, setBtForm] = useState<BacktestForm | null>(null);
  const [tick, setTick] = useState(0);
  const { events, connected } = useEvents();
  const health = useApi<Json>("/api/health", [], 10000);
  const ds = useApi<Json>("/api/data/datasets");
  const ov = useApi<Json>("/api/overview", [tick, events.length]);
  const assets: string[] = ds.data?.manifest ? Object.keys(ds.data.manifest.assets) : [];
  const [clock, setClock] = useState("");
  useEffect(() => {
    const id = setInterval(() => setClock(new Date().toISOString().slice(11, 19) + " UTC"), 1000);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="min-h-screen flex">
      <NeuralBackground />
      <aside className="w-56 shrink-0 h-screen sticky top-0 border-r border-white/5 bg-ink/80 backdrop-blur flex flex-col">
        <div className="px-5 py-5">
          <div className="text-[22px] font-black tracking-[0.3em] bg-gradient-to-r from-neon via-magenta to-volt bg-clip-text text-transparent">CIT</div>
          <div className="text-[10px] tracking-[0.25em] text-zinc-500 uppercase">Crypto Intelligence Terminal</div>
        </div>
        <nav className="flex-1 px-2 space-y-1">
          {TABS.map((t) => (
            <button key={t.id} onClick={() => setTab(t.id)}
              className={`relative w-full flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${tab === t.id ? "text-white" : "text-zinc-500 hover:text-zinc-200"}`}>
              {tab === t.id && <motion.span layoutId="navglow" className="absolute inset-0 rounded-lg bg-gradient-to-r from-neon/25 to-transparent border border-neon/30" />}
              <span className="relative w-4 text-center text-neon">{t.icon}</span><span className="relative">{t.label}</span>
            </button>))}
        </nav>
        <div className="p-4 text-[10px] text-zinc-500 space-y-1 border-t border-white/5">
          <div className="flex justify-between"><span>API</span>{SNAPSHOT ? <span className="text-amber">{health.data ? "static snapshot" : "loading snapshot"}</span>
            : <span className={health.data?.ok ? "text-profit" : "text-loss"}>{health.data?.ok ? "online" : "offline"}</span>}</div>
          <div className="flex justify-between"><span>Event stream</span><span className={connected ? "text-profit" : "text-amber"}>{SNAPSHOT ? "snapshot" : connected ? "websocket" : "polling"}</span></div>
          <div className="flex justify-between"><span>Version</span><span>{health.data?.version ?? "—"}</span></div>
        </div>
      </aside>

      <main className="flex-1 min-w-0">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-white/5 bg-void/80 backdrop-blur px-6 py-3">
          <div className="flex items-center gap-3">
            <div className="text-sm font-semibold tracking-[0.2em] uppercase text-zinc-200">{TABS.find((t) => t.id === tab)?.label}</div>
            <Badge color="volt">{tab === "paper" ? "paper trading" : "historical simulation"}</Badge>
            <Badge color="zinc">no live orders</Badge>
            {SNAPSHOT && <Badge color="amber">read-only snapshot · {health.data?.snapshot_taken ?? ""}</Badge>}
            {ov.data?.emergency_stop && <Badge color="loss">emergency stop engaged</Badge>}
          </div>
          <div className="flex items-center gap-4 text-[11px] text-zinc-500 num">
            <span>{assets.length ? `${assets.length} assets · Binance spot 5m` : SNAPSHOT ? "loading snapshot…" : "no dataset"}</span>
            <span className="text-zinc-300">{clock}</span>
          </div>
        </header>
        <div className="p-6">
          {!health.data?.ok && health.error && (
            <div className="mb-4 rounded-lg border border-loss/40 bg-loss/10 p-3 text-sm text-loss">
              Backend not reachable. Start it with: <span className="num">cd backend; python -m uvicorn cit.api.main:app --port 8000</span>
            </div>)}
          <AnimatePresence mode="wait">
            <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.18 }}>
              {tab === "overview" && <Overview events={events} go={setTab} />}
              {tab === "memory" && assets.length > 0 && <MemoryView assets={assets} />}
              {tab === "scanner" && <Scanner />}
              {tab === "evolve" && <EvolveView />}
              {tab === "agents" && <AgentsView />}
              {tab === "network" && <NetworkView events={events} />}
              {tab === "backtest" && assets.length > 0 && <BacktestTerminal assets={assets} initialForm={btForm} onRunDone={() => setTick(tick + 1)} />}
              {tab === "lab" && assets.length > 0 && <StrategyLab assets={assets} openInBacktest={(f) => { setBtForm(f); setTab("backtest"); }} />}
              {tab === "research" && <ResearchView />}
              {tab === "paper" && <PaperView />}
              {tab === "risk" &&<RiskTerminal onChange={() => setTick(tick + 1)} />}
            </motion.div>
          </AnimatePresence>
        </div>
      </main>
    </div>
  );
}
