"""FastAPI service for the Visual Command Centre.

Every number served here is computed from stored market data or saved run outputs. Synthetic
results are labelled kind=SYNTHETIC. There are no order endpoints of any kind.

    uvicorn cit.api.main:app --port 8000      (run from ./backend)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sklearn.decomposition import PCA

from .. import __version__, events
from ..config import ROOT, Config, deep_merge, load_config
from ..data.store import fetch_dataset, load_manifest, load_panel
from ..engines.memory import MemoryEngine
from ..engines.registry import EDGES, ENGINES
from ..features import build_features
from ..pipeline import RUNS_DIR, run_pipeline
from ..strategies import STRATEGIES

STATE = ROOT / "state"
RISK_FILE = STATE / "risk_overrides.json"
STRAT_DIR = STATE / "strategies"

app = FastAPI(title="Crypto Intelligence Terminal API", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                   allow_methods=["*"], allow_headers=["*"])

_pool = ThreadPoolExecutor(max_workers=1)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


# ---------------------------------------------------------------- helpers
def _clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return f if np.isfinite(f) else None
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def _risk_overrides() -> dict:
    return json.loads(RISK_FILE.read_text()) if RISK_FILE.exists() else {}


def current_config(extra: dict | None = None) -> Config:
    return load_config(overrides=deep_merge({"risk": _risk_overrides()}, extra or {}))


def _list_runs() -> list[dict]:
    out = []
    if not RUNS_DIR.exists():
        return out
    for d in sorted(RUNS_DIR.iterdir(), reverse=True):
        f = d / "summary.json"
        if d.is_dir() and f.exists():
            s = json.loads(f.read_text())
            out.append({"run_id": s["run_id"], "created_at_utc": s["created_at_utc"], "kind": s["kind"],
                        "note": s.get("note", ""), "headline": s["headline"], "test_unsealed": s["test_unsealed"],
                        "config_hash": s["config_hash"], "strategy": s["config"]["strategy"]["name"],
                        "memory_queries": s["memory"]["queries"]})
    return out


def _run_dir(run_id: str) -> Path:
    if not re.fullmatch(r"[0-9A-Za-z\-]+", run_id):
        raise HTTPException(400, "bad run id")
    d = RUNS_DIR / run_id
    if not (d / "summary.json").exists():
        raise HTTPException(404, "run not found")
    return d


@lru_cache(maxsize=2)
def _memory_context(cfg_hash: str, data_key: str):
    cfg = current_config()
    panel = load_panel(cfg)
    fs = build_features(panel, cfg.memory)
    return cfg, panel, fs, MemoryEngine(fs, cfg.memory)


def memory_context():
    cfg = current_config()
    m = load_manifest(cfg)
    if m is None:
        raise HTTPException(409, "No historical dataset yet. Run `python -m cit.cli fetch`.")
    return _memory_context(cfg.hash(), m["fetched_at_utc"])


# ---------------------------------------------------------------- system
@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__, "mode": current_config().project.mode, "time": time.time()}


@app.get("/api/engines")
def engines():
    return {"engines": ENGINES, "edges": [{"source": a, "target": b} for a, b in EDGES]}


@app.get("/api/store")
def store():
    """Embedded storage status: SQLite event log and market mirror (counts and time ranges)."""
    from .. import db as _db
    from ..live import recorder
    cfg = current_config()
    for kind in recorder.KINDS:
        recorder.sync(cfg, kind)
    ev = events.recent(0, 1)
    return {"events_db": str(events._db_path().relative_to(ROOT)), "last_event_seq": ev[-1]["seq"] if ev else 0,
            "market_db": str(recorder.market_db(cfg).relative_to(ROOT)), **_db.store_status(recorder.market_db(cfg)),
            "note": "JSONL recordings remain the source of truth; market.db mirrors them and stores live candles."}


@app.get("/api/events")
def get_events(after: int = 0, limit: int = 200):
    return {"events": _clean(events.recent(after, limit))}


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await ws.accept()
    last = 0
    try:
        while True:
            batch = events.recent(last, 200)
            if batch:
                last = batch[-1]["seq"]
                await ws.send_text(json.dumps(_clean(batch), default=str))
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, RuntimeError):
        return


# ---------------------------------------------------------------- paper trading / live public data
PAPER_DIR = STATE / "paper"


def _pid_alive(pid: int | None) -> bool:
    """True if a process with this pid exists. Never signals it (os.kill would terminate on Windows)."""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259               # STILL_ACTIVE
    return Path(f"/proc/{int(pid)}").exists()


def _paper_runner() -> dict:
    f = PAPER_DIR / "runner.json"
    if not f.exists():
        return {"state": "NOT_RUNNING"}
    d = json.loads(f.read_text())
    age = time.time() - d.get("updated_ms", 0) / 1000
    alive = d.get("state") == "running" and age < 120 and _pid_alive(d.get("pid"))
    return {**d, "state": "RUNNING" if alive else "NOT_RUNNING", "heartbeat_age_s": round(age, 1)}


@app.get("/api/paper")
def paper_status(decisions: int = Query(200, ge=0, le=3000)):
    f = PAPER_DIR / "ledger.json"
    led = json.loads(f.read_text()) if f.exists() else None
    sp = PAPER_DIR / "selection.json"
    out: dict[str, Any] = {"runner": _paper_runner(), "kind": "PAPER", "ledger": None,
                           "selection": json.loads(sp.read_text()) if sp.exists() else None,
                           "default_strategy": current_config().live.strategy}
    if led:
        led.pop("sim", None)
        led["decisions"] = led["decisions"][-decisions:][::-1] if decisions else []
        led["n_trades"] = len(led["trades"])
        led["net_pnl"] = led["equity"] - led["starting_capital"]
        out["ledger"] = led
    return _clean(out)


class PaperStart(BaseModel):
    strategy_id: str | None = None      # a saved strategy to paper-trade
    default: bool = False               # go back to the configured [live] strategy


def _set_paper_selection(req: "PaperStart") -> dict | None:
    from ..live.paper import trader_overrides
    sel_path = PAPER_DIR / "selection.json"
    if req.default:
        sel_path.unlink(missing_ok=True)
        return None
    if not req.strategy_id:
        return json.loads(sel_path.read_text()) if sel_path.exists() else None
    rec = _load_strategy(req.strategy_id)
    try:
        ov, assets = trader_overrides({"overrides": rec["overrides"]})
        cfg = current_config(ov)
        if assets and set(assets) - set(cfg.data.assets):
            raise ValueError("strategy assets are not all configured")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"cannot paper-trade '{rec['name']}': {e}") from e
    sel = {"strategy_id": rec["id"], "name": rec["name"], "description": rec.get("description"),
           "overrides": rec["overrides"], "selected_ms": int(time.time() * 1000)}
    sel_path.write_text(json.dumps(sel, indent=2))
    return sel


@app.post("/api/paper/start")
def paper_start(req: PaperStart | None = None):
    import subprocess
    import sys
    req = req or PaperStart()
    if _paper_runner()["state"] == "RUNNING":
        if req.strategy_id or req.default:
            raise HTTPException(409, "Stop the paper loop before switching strategy.")
        return {"started": False, "detail": "already running"}
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    sel = _set_paper_selection(req)
    (PAPER_DIR / "stop.flag").unlink(missing_ok=True)
    log_path = PAPER_DIR / "runner.log"
    backend = ROOT / "backend"
    if os.name == "nt":
        # Create the loop through WMI so its parent is the WMI service, not this API process: the
        # loop then survives API restarts (a process-tree kill of the server cannot reach it).
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe")
        exe = pyw if pyw.exists() else exe
        cmdline = f'"{exe}" -m cit.live --log "{log_path}"'
        ps = ("$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
              f"@{{CommandLine='{cmdline.replace(chr(39), chr(39) * 2)}'; CurrentDirectory='{backend}'}}; "
              "exit $r.ReturnValue")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise HTTPException(500, f"could not start paper loop (WMI code {r.returncode}): {r.stderr[:200]}")
    else:
        log = open(log_path, "a")
        subprocess.Popen([sys.executable, "-m", "cit.live"], cwd=str(backend), stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    events.emit("STRATEGY_LAB", "paper_start_requested", "PAPER trading loop start requested from dashboard",
                strategy=(sel or {}).get("name", "configured default"))
    return {"started": True, "selection": sel}


@app.post("/api/paper/stop")
def paper_stop():
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    (PAPER_DIR / "stop.flag").write_text("stop")
    return {"stopping": True}


AGENTS_FRESH_MS = 20 * 60 * 1000
SKILLS_DIR = ROOT / ".claude" / "skills"


def _ai_drafts() -> list[dict]:
    from ..agents import AI_DRAFTS
    out = []
    for p in sorted(AI_DRAFTS.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if AI_DRAFTS.exists() else []:
        first = next((ln.lstrip("# ").strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("#")), p.stem)
        out.append({"name": p.name, "title": first, "modified_ms": int(p.stat().st_mtime * 1000), "bytes": p.stat().st_size})
    return out


@app.get("/api/agents")
def agents_status(refresh: bool = False):
    """Rule-based agent findings (computed by the paper loop every 15 min, or here when stale) plus
    the AI-written drafts produced by the Claude Code research skills (listed, never acted on)."""
    from .. import agents as ag
    p = STATE / "agents" / "latest.json"
    cur = None
    try:
        cur = json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        cur = None
    if refresh or cur is None or time.time() * 1000 - cur.get("generated_ms", 0) > AGENTS_FRESH_MS:
        cur = ag.run_all(ag.default_ctx())
        ag.save(cur)
    skills = sorted(d.name for d in SKILLS_DIR.iterdir() if (d / "SKILL.md").exists()) if SKILLS_DIR.exists() else []
    return _clean({**cur, "drafts": _ai_drafts(), "skills": skills})


@app.get("/api/agents/drafts/{name}")
def agent_draft(name: str):
    from ..agents import AI_DRAFTS
    if not re.fullmatch(r"[\w.-]+\.md", name) or ".." in name:
        raise HTTPException(400, "invalid draft name")
    f = AI_DRAFTS / name
    if not f.exists():
        raise HTTPException(404, "no such draft")
    return {"name": name, "kind": "AI_DRAFT", "markdown": f.read_text(encoding="utf-8")}


@app.get("/api/liquidity")
def liquidity(hours: float = Query(24, gt=0, le=24 * 90)):
    from ..live import recorder
    cfg = current_config()
    since = int((time.time() - hours * 3600) * 1000)
    summ = recorder.liquidity_summary(cfg, since)
    book = recorder.load_indexed(cfg, "orderbook", since)
    der = recorder.load_indexed(cfg, "derivatives", since)
    latest_book = book.sort_values("ts").groupby("asset").tail(1).to_dict("records") if len(book) else []
    latest_der = der.sort_values("ts").groupby("asset").tail(1).to_dict("records") if len(der) else []
    spread_series = []
    if len(book):
        b = book.assign(minute=(book["ts"] // 300_000) * 300_000)
        spread_series = b.groupby(["asset", "minute"])["spread_bps"].median().reset_index().to_dict("records")
    return _clean({"kind": "LIVE_PUBLIC", "hours": hours, "summary": summ, "latest_book": latest_book,
                   "latest_derivatives": latest_der, "spread_series": spread_series,
                   "assumed_half_spread_bps": cfg.execution.half_spread_bps,
                   "assumed_cost_per_side_bps": cfg.execution.half_spread_bps + cfg.execution.slippage_bps,
                   "study005": _study005_status(cfg)})


def _study005_status(cfg) -> dict | None:
    from .. import study005
    res = study005.OUT / "results.json"
    if res.exists():
        r = json.loads(res.read_text())
        return {"complete": True, "label": r["label"], "primary": r["primary"]}
    try:
        w = study005.status(cfg)["window"]
    except Exception as e:                           # status must never break the liquidity view
        return {"error": str(e)[:200]}
    # `complete` means "has results"; a closed window without results yet is only `window_closed`
    return {**w, "complete": False, "window_closed": bool(w.get("complete")), "min_days": study005.MIN_DAYS, "min_snapshots": study005.MIN_SNAPSHOTS}


@app.get("/api/overview")
def overview():
    cfg = current_config()
    runs = _list_runs()
    latest_hist = next((r for r in runs if r["kind"] == "HISTORICAL"), None)
    manifest = load_manifest(cfg)
    with _lock:
        active_jobs = [j for j in _jobs.values() if j["status"] in ("queued", "running")]
    return _clean({
        "mode": cfg.project.mode,
        "paper_trading": {"status": _paper_runner()["state"],
                          "detail": "PAPER ledger on live public data — see the Paper tab. No orders are ever sent."},
        "latest_historical_run": latest_hist,
        "simulated_portfolio": None if not latest_hist else {
            "source": f"backtest {latest_hist['run_id']} ({latest_hist['headline']['primary_split']} split)",
            "starting": cfg.execution.starting_capital,
            "ending": cfg.execution.starting_capital + (latest_hist["headline"]["net_pnl"] or 0),
            "net_pnl": latest_hist["headline"]["net_pnl"], "return_pct": latest_hist["headline"]["return_pct"]},
        "runs": len(runs),
        "total_evaluated_queries": sum(r["memory_queries"] for r in runs),
        "total_opportunities_latest": latest_hist["headline"]["opportunities"] if latest_hist else 0,
        "active_strategies": [cfg.strategy.name],
        "scanner": {"status": "HISTORICAL_SNAPSHOT" if manifest else "NO_DATA",
                    "dataset_fetched_at_utc": manifest and manifest["fetched_at_utc"]},
        "jobs_running": len(active_jobs),
        "emergency_stop": cfg.risk.emergency_stop,
        "engines": [{"id": e["id"], "name": e["name"], "status": e["status"]} for e in ENGINES],
    })


# ---------------------------------------------------------------- data / scanner
@app.get("/api/data/datasets")
def datasets():
    cfg = current_config()
    return _clean({"manifest": load_manifest(cfg)})


@app.post("/api/data/refresh")
def refresh_data():
    job_id = uuid.uuid4().hex[:10]
    cfg = current_config()

    def work():
        _jobs[job_id].update(status="running", message="downloading public candles")
        events.emit("RADAR", "data_refresh", f"Refreshing {len(cfg.data.assets)} assets from {cfg.data.source}")
        try:
            fetch_dataset(cfg, log=lambda m: _jobs[job_id].update(message=m))
            _memory_context.cache_clear()
            _jobs[job_id].update(status="done", progress=1.0, message="dataset refreshed")
            events.emit("RADAR", "data_refreshed", "Historical dataset refreshed")
        except Exception as e:  # noqa: BLE001 — surface any failure to the UI
            _jobs[job_id].update(status="error", message=str(e))
            events.emit("RADAR", "error", f"Data refresh failed: {e}")

    _jobs[job_id] = {"job_id": job_id, "type": "data_refresh", "status": "queued", "progress": 0.0, "message": ""}
    _pool.submit(work)
    return _jobs[job_id]


@app.get("/api/evolve")
def evolve_cycles():
    """EVOLVE cycles, verdicts and the validation-look ledger. Read-only: cycles are run from the
    CLI (they are research decisions) and EVOLVE never deploys anything."""
    from .. import evolve
    cycles = evolve.all_cycles()
    for c in cycles:
        f = evolve.EVOLVE_DIR / c["cycle"] / "dev_results.csv"
        if f.exists():
            df = pd.read_csv(f)
            traded = df[df["trades"] > 0]                     # configurations that never traded say nothing
            c["dev_top"] = traded.sort_values(["net_pnl", "i"], ascending=[False, True]).head(10).to_dict("records")
            c["dev_summary"] = {"configs": int(len(df)), "with_trades": int((df["trades"] > 0).sum()),
                                "positive": int((df["net_pnl"] > 0).sum()),
                                "median_trade_bps": float(df.loc[df["trades"] > 0, "mean_bps"].median())
                                if (df["trades"] > 0).any() else None}
    looks = len(evolve._ledger(evolve.EVOLVE_DIR)["screens"])
    return _clean({"cycles": cycles, "validation_looks": looks, "next_alpha": evolve.alpha_k(looks + 1),
                   "next_z": evolve.z_k(looks + 1), "gates": evolve.GATES, "protocol": evolve.PROTOCOL})


@app.get("/api/evolve/analyze/{target}")
def evolve_analyze(target: str):
    from .. import evolve
    if target == "paper":
        p = PAPER_DIR / "ledger.json"
        if not p.exists():
            raise HTTPException(404, "no paper ledger yet")
        return _clean(evolve.analyze_paper(p))
    return _clean(evolve.analyze_run(_run_dir(target)))


@app.get("/api/radar")
def radar_latest():
    """Live RADAR scan written by the paper loop each bar (read-only; never trades)."""
    p = STATE / "radar" / "latest.json"
    if not p.exists():
        return {"live": False, "reason": "RADAR runs inside the paper loop; start it from the Paper tab."}
    try:
        d = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {"live": False, "reason": "RADAR file is being written; retry"}
    age_min = (time.time() * 1000 - d["computed_ms"]) / 60000
    d["age_minutes"] = age_min
    d["live"] = age_min <= 15 and _paper_runner()["state"] == "RUNNING"
    if not d["live"]:
        d["reason"] = f"last scan {age_min:.0f} min ago; paper loop {_paper_runner()['state'].lower()}"
    return _clean(d)


@app.get("/api/scanner")
def scanner():
    cfg, panel, fs, eng = memory_context()
    T = len(panel.ts)
    rows = []
    for j, a in enumerate(panel.assets):
        c = panel.close[:, j]
        lr = np.diff(np.log(c[-289:]))
        qi_all = np.nonzero(fs.asset == j)[0]
        latest = eng.explain(int(qi_all[-1]))["stats"] if len(qi_all) else None
        rows.append({
            "asset": a, "price": c[-1],
            "change_30m_pct": (c[-1] / c[-7] - 1) * 100, "change_1h_pct": (c[-1] / c[-13] - 1) * 100,
            "change_24h_pct": (c[-1] / c[-289] - 1) * 100,
            "quote_volume_24h": float(np.nansum(panel.quote_volume[-288:, j])),
            "quote_volume_30m": float(np.nansum(panel.quote_volume[-6:, j])),
            "volatility_24h_pct": float(np.nanstd(lr, ddof=1) * np.sqrt(288) * 100),
            "memory_class": latest and latest["cls"], "memory_direction": latest and latest["direction"],
            "memory_exp_ret_bps": latest and latest["exp_ret"] * 1e4, "memory_p_up": latest and latest["p_up"],
            "edge_after_costs_bps": latest and (latest["exp_ret"] * latest["direction"] * 1e4
                                                 - cfg.execution.round_trip_cost_bps if latest["direction"] else None),
            "spark": [round(float(x), 8) for x in c[-96:]],
        })
    ranked = sorted(rows, key=lambda r: -(r["edge_after_costs_bps"] if r["edge_after_costs_bps"] is not None else -1e9))
    for i, r in enumerate(ranked):
        r["rank"] = i + 1
    age_min = (time.time() * 1000 - (panel.ts[-1] + panel.step_ms)) / 60000
    return _clean({"kind": panel.kind, "as_of_ts": int(panel.ts[-1]), "age_minutes": age_min,
                   "stale": age_min > cfg.data.stale_after_minutes, "round_trip_cost_bps": cfg.execution.round_trip_cost_bps,
                   "liquidity_note": "Spread/depth not available from candle data; costs use configured assumptions.",
                   "rows": ranked, "bars": T})


@app.get("/api/candles/{asset}")
def candles(asset: str, bars: int = Query(576, le=5000)):
    cfg, panel, _, _ = memory_context()
    if asset not in panel.assets:
        raise HTTPException(404, "unknown asset")
    j = panel.assets.index(asset)
    s = slice(-bars, None)
    return _clean({"asset": asset, "kind": panel.kind, "candles": [
        {"time": int(t // 1000), "open": o, "high": h, "low": l, "close": c, "volume": v}
        for t, o, h, l, c, v in zip(panel.ts[s], panel.open[s, j], panel.high[s, j], panel.low[s, j],
                                    panel.close[s, j], panel.volume[s, j]) if np.isfinite(c)]})


# ---------------------------------------------------------------- memory
@app.get("/api/memory/snapshot")
def memory_snapshot(asset: str = "BTC", ts: int | None = None, cloud_points: int = Query(3000, le=8000)):
    cfg, panel, fs, eng = memory_context()
    if asset not in panel.assets:
        raise HTTPException(404, "unknown asset")
    j = panel.assets.index(asset)
    cand = np.nonzero(fs.asset == j)[0]
    if ts is not None:
        cand = cand[panel.ts[fs.t[cand]] <= ts]
    if not len(cand):
        raise HTTPException(404, "no valid feature vector at that time")
    qi = int(cand[-1])
    ex = eng.explain(qi)
    q_bar = int(fs.t[qi])
    pos = int(np.searchsorted(eng.bank_e, q_bar, side="right"))
    bank = eng.bank[:pos]
    rng = np.random.default_rng(0)
    sample = rng.choice(bank, size=min(cloud_points, len(bank)), replace=False) if len(bank) else bank
    pca = PCA(n_components=3, random_state=0).fit(fs.X[sample])
    nb_idx = np.array([n["fs_index"] for n in ex["neighbours"]], dtype=int)
    proj = lambda idx: pca.transform(fs.X[idx]).round(4).tolist()  # noqa: E731
    return _clean({
        "kind": panel.kind, **ex,
        "thresholds": {"k": cfg.memory.k, "bandwidth": cfg.memory.bandwidth,
                       "novelty_threshold": cfg.memory.novelty_threshold,
                       "agreement_threshold": cfg.memory.agreement_threshold, "embargo_bars": cfg.memory.embargo_bars},
        "projection": {
            "method": "PCA (3 components) of 6-D trailing-volatility-normalised 5m return vectors",
            "explained_variance_pct": (pca.explained_variance_ratio_ * 100).round(2).tolist(),
            "fitted_on": f"random sample of {len(sample)} memories eligible at query time",
            "cloud": {"xyz": proj(sample) if len(sample) else [], "forward_return": fs.y[sample].round(6).tolist()},
            "neighbours": proj(nb_idx) if len(nb_idx) else [],
            "query": proj(np.array([qi]))[0],
        },
    })


# ---------------------------------------------------------------- backtests
class BacktestRequest(BaseModel):
    strategy_id: str | None = None
    overrides: dict = Field(default_factory=dict)
    unseal_test: bool = False
    synthetic: bool = False
    note: str = ""


@app.post("/api/backtests")
def start_backtest(req: BacktestRequest):
    extra = {}
    if req.strategy_id:
        extra = _load_strategy(req.strategy_id)["overrides"]
    extra = deep_merge(extra, req.overrides)
    if "risk" in extra and extra["risk"].get("allow_leverage"):
        raise HTTPException(400, "Leverage cannot be enabled.")
    try:
        cfg = current_config(extra)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    job_id = uuid.uuid4().hex[:10]
    _jobs[job_id] = {"job_id": job_id, "type": "backtest", "status": "queued", "progress": 0.0, "message": "queued",
                     "run_id": None, "synthetic": req.synthetic}

    def work():
        _jobs[job_id].update(status="running")
        try:
            s = run_pipeline(cfg=cfg, synthetic=req.synthetic, unseal_test=req.unseal_test, note=req.note,
                             progress=lambda f, m: _jobs[job_id].update(progress=round(f, 4), message=m))
            _jobs[job_id].update(status="done", progress=1.0, run_id=s["run_id"], message="done")
        except Exception as e:  # noqa: BLE001
            _jobs[job_id].update(status="error", message=f"{type(e).__name__}: {e}")
            events.emit("STRATEGY_LAB", "error", f"Backtest failed: {e}")

    _pool.submit(work)
    return _jobs[job_id]


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(404, "job not found")
    return _jobs[job_id]


@app.get("/api/backtests")
def list_backtests():
    return _clean({"runs": _list_runs()})


@app.get("/api/backtests/{run_id}")
def get_backtest(run_id: str):
    d = _run_dir(run_id)
    s = json.loads((d / "summary.json").read_text())
    s["equity"] = json.loads((d / "equity.json").read_text())
    return _clean(s)


@app.get("/api/backtests/{run_id}/trades")
def get_trades(run_id: str, split: str | None = None, limit: int = Query(2000, le=20000)):
    d = _run_dir(run_id)
    try:
        t = pd.read_csv(d / "trades.csv")
    except pd.errors.EmptyDataError:
        return {"trades": []}
    if split:
        t = t[t["split"] == split]
    return _clean({"trades": t.tail(limit).to_dict("records"), "total": int(len(t))})


@app.get("/api/backtests/{run_id}/decisions")
def get_decisions(run_id: str, split: str | None = None, status: str | None = None,
                  limit: int = Query(500, le=20000)):
    d = _run_dir(run_id)
    t = pd.read_parquet(d / "decisions.parquet")
    if len(t) == 0:
        return {"decisions": [], "total": 0}
    if split:
        t = t[t["split"] == split]
    if status:
        t = t[t["status"] == status.upper()]
    return _clean({"decisions": t.tail(limit).to_dict("records"), "total": int(len(t))})


# ---------------------------------------------------------------- research studies
@app.get("/api/studies")
def list_studies():
    return [sid for sid in ("002", "003", "004", "007") if (ROOT / "reports" / f"study_{sid}_protocol.md").exists()]


@app.get("/api/studies/{sid}")
def study(sid: str):
    if sid not in ("002", "003", "004", "007"):
        raise HTTPException(404, "unknown study")
    d = ROOT / "reports" / f"study_{sid}"
    proto = ROOT / "reports" / f"study_{sid}_protocol.md"
    out: dict[str, Any] = {"protocol": proto.read_text(encoding="utf-8") if proto.exists() else None,
                           "status": "not_started"}
    if (d / "engines.json").exists():
        out["engines"] = json.loads((d / "engines.json").read_text())
    if (d / "all_configs.csv").exists():
        res = pd.read_csv(d / "all_configs.csv")
        if sid == "004":                         # momentum: family plays the role of "feature set"
            res["feature_set"] = res["family"]
            res["label"] = [f"{f} {p}{'' if f == 'breakout' else f' ≥{th}'} · {'reversal' if sg < 0 else 'continuation'} · gate {g}"
                            for f, p, th, sg, g in zip(res["family"], res["param"], res["threshold"], res["sign"], res["gate"])]
            for c in ("k", "bandwidth", "novelty_q", "agreement"):
                res[c] = None
        if sid == "007":                         # taker flow: continuation vs reversal plays "feature set"
            res["feature_set"] = np.where(res["sign"] > 0, "continuation", "reversal")
            res["label"] = [f"taker flow {int(L) * 5}m z{'≥' if sg > 0 else '≤−'}{th} · {'continuation' if sg > 0 else 'reversal'}"
                            for L, th, sg in zip(res["L"], res["threshold"], res["sign"])]
            for c in ("k", "bandwidth", "novelty_q", "agreement"):
                res[c] = None
        out["status"] = "searched"
        out["configs"] = len(res)
        cols = ["H", "feature_set", "k", "bandwidth", "novelty_q", "agreement", "dev_n", "dev_mean_bps", "dev_t",
                "val_n", "val_mean_bps", "val_t"] + (["label"] if sid in ("004", "007") else [])
        out["top_by_dev"] = res.sort_values("dev_t", ascending=False).head(25)[cols].to_dict("records")
        out["scatter"] = res[["dev_t", "val_t", "dev_n", "H", "feature_set"]].dropna().to_dict("records")
        g = res[res["dev_n"] >= (200 if sid == "002" else 300)].groupby(["H", "feature_set"])
        out["by_horizon"] = g.agg(best_dev_t=("dev_t", "max"), median_dev_mean_bps=("dev_mean_bps", "median"),
                                  median_val_mean_bps=("val_mean_bps", "median"), configs=("dev_t", "size")).reset_index().to_dict("records")
        ok = res[res["val_n"] >= 200]
        if len(ok):
            out["best_on_validation_for_reference"] = ok.sort_values("val_t", ascending=False).iloc[0][cols].to_dict()
        out["dev_val_t_correlation"] = float(res[["dev_t", "val_t"]].corr().iloc[0, 1])
        out["metric"] = "raw forward return" if sid == "002" else "excess over cross-sectional market move"
    if (d / "part_a.json").exists():
        out["part_a"] = json.loads((d / "part_a.json").read_text())
    if (d / "selection.json").exists():
        out["selection"] = json.loads((d / "selection.json").read_text())
    if (d / "validation.json").exists():
        out["validation"] = json.loads((d / "validation.json").read_text())
        out["status"] = "validated"
    return _clean(out)


# ---------------------------------------------------------------- strategy lab
class StrategyDoc(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = ""
    overrides: dict = Field(default_factory=dict)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "strategy"


def _load_strategy(sid: str) -> dict:
    p = STRAT_DIR / f"{_slug(sid)}.json"
    if not p.exists():
        raise HTTPException(404, "strategy not found")
    return json.loads(p.read_text())


@app.get("/api/strategies")
def list_strategies():
    STRAT_DIR.mkdir(parents=True, exist_ok=True)
    saved = [json.loads(p.read_text()) for p in sorted(STRAT_DIR.glob("*.json"))]
    cfg = current_config()
    return _clean({"builtin": STRATEGIES, "saved": saved, "defaults": {
        "strategy": cfg.to_dict()["strategy"], "memory": cfg.to_dict()["memory"], "execution": cfg.to_dict()["execution"]}})


@app.post("/api/strategies")
def save_strategy(doc: StrategyDoc):
    try:
        current_config(doc.overrides)                     # validate before saving
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    STRAT_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"id": _slug(doc.name), **doc.model_dump(), "saved_at": time.time()}
    (STRAT_DIR / f"{rec['id']}.json").write_text(json.dumps(rec, indent=2))
    events.emit("STRATEGY_LAB", "strategy_saved", f"Strategy '{doc.name}' saved")
    return rec


@app.delete("/api/strategies/{sid}")
def delete_strategy(sid: str):
    p = STRAT_DIR / f"{_slug(sid)}.json"
    if p.exists():
        p.unlink()
    return {"deleted": sid}


class NLRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    name: str | None = Field(None, max_length=60)


@app.post("/api/strategies/natural-language")
def nl_strategy(req: NLRequest):
    """Interpret text deterministically (cit/nl.py; no LLM). Returns what was understood, any assumed
    defaults, unrecognised words and refusals. Nothing is saved."""
    from ..nl import parse
    return _clean(parse(req.text, current_config().data.assets))


@app.post("/api/strategies/natural-language/save")
def nl_strategy_save(req: NLRequest):
    """Re-parse on the server and save only if nothing was unrecognised or refused."""
    from ..nl import parse
    if not req.name:
        raise HTTPException(400, "name required")
    r = parse(req.text, current_config().data.assets)
    if not r["ok"]:
        raise HTTPException(400, " ".join(r["problems"]))
    try:
        current_config(r["overrides"])
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e
    STRAT_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"id": _slug(req.name), "name": req.name, "description": r["description"], "overrides": r["overrides"],
           "source": "natural_language", "text": req.text, "understood": r["understood"], "saved_at": time.time()}
    (STRAT_DIR / f"{rec['id']}.json").write_text(json.dumps(rec, indent=2))
    events.emit("STRATEGY_LAB", "strategy_saved", f"Rule strategy '{req.name}' saved from natural language",
                rule=r["description"])
    return rec


# ---------------------------------------------------------------- risk
class RiskUpdate(BaseModel):
    max_gross_exposure: float | None = Field(None, gt=0, le=1)
    max_position_fraction: float | None = Field(None, gt=0, le=1)
    max_daily_loss_frac: float | None = Field(None, gt=0, le=1)
    max_drawdown_frac: float | None = Field(None, gt=0, le=1)
    min_quote_volume_30m: float | None = Field(None, ge=0)


@app.get("/api/risk")
def get_risk():
    cfg = current_config()
    return {"risk": cfg.to_dict()["risk"], "overrides": _risk_overrides(),
            "execution": {"position_fraction": cfg.execution.position_fraction,
                          "max_positions": cfg.execution.max_positions},
            "paper_trading": _paper_runner()["state"], "leverage": "DISABLED (hard-coded)",
            "live_trading": "NOT IMPLEMENTED — no exchange credentials or order endpoints exist"}


@app.put("/api/risk")
def put_risk(upd: RiskUpdate):
    ov = _risk_overrides()
    ov.update({k: v for k, v in upd.model_dump().items() if v is not None})
    try:
        current_config({"risk": ov})
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    STATE.mkdir(parents=True, exist_ok=True)
    RISK_FILE.write_text(json.dumps(ov, indent=2))
    _memory_context.cache_clear()
    events.emit("GUARDIAN", "limits_updated", "Risk limits updated", **ov)
    return get_risk()


class EmergencyStop(BaseModel):
    active: bool


@app.post("/api/risk/emergency-stop")
def emergency_stop(req: EmergencyStop):
    ov = _risk_overrides()
    ov["emergency_stop"] = req.active
    STATE.mkdir(parents=True, exist_ok=True)
    RISK_FILE.write_text(json.dumps(ov, indent=2))
    _memory_context.cache_clear()
    events.emit("GUARDIAN", "emergency_stop", f"Emergency stop {'ENGAGED' if req.active else 'released'}",
                active=req.active)
    return get_risk()
