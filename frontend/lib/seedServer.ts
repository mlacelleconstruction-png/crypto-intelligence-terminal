import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { snapshotFile } from "./snapshotPath";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Json = any;

/** Build-time only (server components): read the exported snapshot JSON that a section renders first.
 *  CIT_SEED_DIR is set by scripts/build_snapshot.py; without it (local dashboard, dev) the seed is empty.
 *  Values are copied from the export unchanged; nothing is computed here. Default selections mirror the
 *  components (latest historical run, first run, first asset, study 007, paper analysis). */
export function seedFor(tab: string): Record<string, Json> {
  const dir = process.env.NEXT_PUBLIC_CIT_SNAPSHOT === "1" ? process.env.CIT_SEED_DIR : undefined;
  if (!dir) return {};
  const seed: Record<string, Json> = {};
  const add = (path: string | undefined | null) => {
    if (!path) return undefined;
    const f = join(dir, snapshotFile(path));
    if (existsSync(f)) seed[path] = JSON.parse(readFileSync(f, "utf-8"));
    return seed[path];
  };
  add("/api/health");
  const ds = add("/api/data/datasets");
  const ov = add("/api/overview");
  add("/api/events?after=0");
  const runs = () => add("/api/backtests")?.runs ?? [];
  switch (tab) {
    case "overview": {
      const id = ov?.latest_historical_run?.run_id;
      if (id) add(`/api/backtests/${id}`);
      break;
    }
    case "memory": {
      const asset = Object.keys(ds?.manifest?.assets ?? {})[0];
      if (asset) add(`/api/memory/snapshot?asset=${asset}`);
      break;
    }
    case "scanner": add("/api/radar"); add("/api/scanner"); break;
    case "network": {
      add("/api/engines");
      const id = runs().find((r: Json) => r.kind === "HISTORICAL")?.run_id;
      if (id) add(`/api/backtests/${id}/decisions?split=val&limit=80`);
      break;
    }
    case "backtest": {
      add("/api/strategies");
      const id = runs()[0]?.run_id;
      if (id) { add(`/api/backtests/${id}`); add(`/api/backtests/${id}/trades?split=val`); }
      break;
    }
    case "lab": add("/api/strategies"); runs(); break;
    case "research": add("/api/studies/007"); break;
    case "evolve": runs(); add("/api/evolve/analyze/paper"); add("/api/evolve"); break;
    case "agents": add("/api/agents"); break;
    case "paper": add("/api/paper?decisions=150"); add("/api/liquidity?hours=24"); add("/api/strategies"); break;
    case "risk": add("/api/risk"); runs(); break;
  }
  return seed;
}
