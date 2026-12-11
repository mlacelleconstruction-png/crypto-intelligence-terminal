"""Live public-data + PAPER trading loop.

    python -m cit.live            # run until stopped (Ctrl+C)
    python -m cit.live --once     # one paper tick + one snapshot round, then exit

Never places orders: market data comes from allowlisted public GET endpoints (feeds.py) and all
fills are simulated by the backtest engine's rules.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import time
import traceback

from .. import events
from ..config import load_config
from . import feeds, recorder
from .paper import STATE_DIR, PaperTrader, load_selection, trader_overrides


def _status(path, **kw) -> bool:
    """Atomic status write. On Windows the replace fails while a reader (API, dashboard) has the
    file open, so retry briefly and, if still locked, skip this heartbeat: a status write must
    never stop paper trading or data collection (it once did, 2026-12-10)."""
    return _write_json(path, {"pid": os.getpid(), "updated_ms": int(time.time() * 1000), **kw})


def _write_json(path, obj) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, default=str))
    for attempt in range(20):
        try:
            tmp.replace(path)
            return True
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
    return False


def hold_awake(on: bool) -> bool:
    """Ask Windows not to idle-sleep while this process runs (SetThreadExecutionState with
    ES_SYSTEM_REQUIRED). Changes no power setting; released on exit or when called with False.
    The display may still turn off; a closed lid or an explicit Sleep still sleeps."""
    import os
    if os.name != "nt":
        return False
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags)) and on


LATEST: dict[str, dict] = {"books": {}, "derivs": {}}     # newest snapshot per asset (for RADAR)


def run_radar(cfg, trader) -> dict:
    """RADAR scan of the newest bar. Read-only: never touches the paper ledger or decisions."""
    from ..engines import radar
    p = trader.panel
    if p is None or not len(p.ts):
        return {"state": "waiting"}
    res = radar.scan(p, len(p.ts) - 1, cfg, int(time.time() * 1000), trader.mem_latest,
                     LATEST["books"], LATEST["derivs"])
    recorder.append(cfg, "radar", [{"ts": res["computed_ms"], "bar_ts": res["bar_ts"], **r} for r in res["rows"]])
    for r in res["rows"]:                                    # display only (not recorded): last 8 h
        c = p.close[-96:, p.assets.index(r["asset"])]
        r["spark"] = [round(float(x), 8) for x in c if x == x]
    _write_json(STATE_DIR / "radar" / "latest.json", res)
    return {"state": "ok", "bar_ts": res["bar_ts"], "tradeable": res["tradeable"],
            "measured_cost_assets": res["measured_cost_assets"]}


def snapshot_round(cfg) -> dict:
    books, derivs, errors = [], [], []
    for a in cfg.data.assets:
        sym = f"{a}{cfg.data.quote}"
        try:
            books.append({"asset": a, **feeds.order_book(sym, cfg.live.book_limit)})
        except feeds.FeedError as e:
            errors.append(f"book {a}: {e}")
        if cfg.live.derivatives:
            try:
                derivs.append({"asset": a, **feeds.derivatives(sym)})
            except feeds.FeedError as e:
                errors.append(f"deriv {a}: {e}")
        time.sleep(0.05)
    LATEST["books"].update({b["asset"]: b for b in books})
    LATEST["derivs"].update({d["asset"]: d for d in derivs})
    recorder.append(cfg, "orderbook", books)
    recorder.append(cfg, "derivatives", derivs)
    return {"books": len(books), "derivatives": len(derivs), "errors": errors[-8:]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cit.live")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--log", default=None, help="append stdout/stderr to this file (used when started detached)")
    args = ap.parse_args(argv)
    if args.log:
        import sys
        fh = open(args.log, "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = fh
    cfg = load_config()
    if cfg.project.mode not in ("historical_simulation", "paper"):
        raise SystemExit("refusing to run outside simulation/paper mode")
    status_file = STATE_DIR / "paper" / "runner.json"
    stop_file = STATE_DIR / "paper" / "stop.flag"
    stop_file.unlink(missing_ok=True)
    status_file.parent.mkdir(parents=True, exist_ok=True)
    # cfg (all assets, TOML) drives data collection and RADAR; the trader may run a saved strategy.
    selection = load_selection()
    trade_ov, trade_assets = trader_overrides(selection)
    tcfg = load_config(overrides=trade_ov)
    sel_meta = {"strategy_id": (selection or {}).get("strategy_id"), "name": (selection or {}).get("name") or tcfg.live.strategy,
                "description": (selection or {}).get("description")}
    _status(status_file, state="running", phase="starting", strategy=tcfg.live.strategy, selection=sel_meta, tick={},
            snapshots={}, error=None)                     # heartbeat before the ~1 min history bootstrap
    awake = hold_awake(cfg.live.keep_awake)
    fetch = lambda sym, start, now: feeds.recent_klines(sym, cfg.data.interval, start_ms=start, now_ms=now)
    trader = PaperTrader(tcfg, fetch, base_overrides=trade_ov, trade_assets=trade_assets, selection=sel_meta,
                         radar_memory=True, candle_store=recorder.market_db(cfg))
    resumed = trader.restore()
    events.emit("STRATEGY_LAB", "paper_start",
                f"PAPER trading {'resumed' if resumed else 'started'}: {sel_meta['name']} ({tcfg.live.strategy}) on live public data "
                f"(no orders are ever sent)", data_kind="PAPER")
    stop = {"flag": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))
    step = trader.step_ms
    next_snap = 0.0
    last_bar_done = None
    tick_info, snap_info, err = {}, {}, None
    radar_due, radar_info = False, {}
    next_agents, agents_info = 0.0, {}
    while not stop["flag"]:
        if stop_file.exists():
            stop_file.unlink(missing_ok=True)
            break
        now = time.time()
        bar_close_ms = int(now * 1000) // step * step                # most recent bar close
        due = last_bar_done != bar_close_ms and now * 1000 >= bar_close_ms + cfg.live.bar_delay_seconds * 1000
        try:
            if due or last_bar_done is None:
                t0 = time.time()
                tick_info = {**trader.tick(), "seconds": round(time.time() - t0, 2)}
                last_bar_done = bar_close_ms
                err = None
                radar_due = True
            if now >= next_snap:
                snap_info = snapshot_round(cfg)
                next_snap = now + cfg.live.snapshot_every_seconds
        except Exception as e:                                       # keep running; surface the error
            err = f"{type(e).__name__}: {e}"
            events.emit("RADAR", "live_error", f"Live loop error: {err}")
            traceback.print_exc()
            last_bar_done = bar_close_ms                             # retry next bar, not in a hot loop
        if radar_due:                                                # after the snapshot: fresh books
            radar_due = False
            try:
                radar_info = run_radar(cfg, trader)
            except Exception as e:                                   # RADAR must never stop the loop
                radar_info = {"state": "error", "error": f"{type(e).__name__}: {e}"}
                traceback.print_exc()
        if cfg.live.agents_every_minutes > 0 and time.time() >= next_agents:
            next_agents = time.time() + 60 * cfg.live.agents_every_minutes
            try:                                                     # watchers must never stop the loop
                from .. import agents
                res = agents.run_all(agents.default_ctx())
                agents.save(res)
                agents_info = {"level": res["level"], "generated_ms": res["generated_ms"]}
            except Exception as e:
                agents_info = {"level": "WARN", "error": f"{type(e).__name__}: {e}"}
                traceback.print_exc()
        _status(status_file, state="running", phase="trading", strategy=tcfg.live.strategy, selection=sel_meta, keep_awake=awake, radar=radar_info, tick=tick_info,
                snapshots=snap_info, error=err, next_bar_close_ms=bar_close_ms + step, agents=agents_info)
        if args.once:
            break
        time.sleep(1.0)
    hold_awake(False)
    _status(status_file, state="stopped", tick=tick_info, snapshots=snap_info, error=err)
    events.emit("STRATEGY_LAB", "paper_stop", "PAPER trading loop stopped", data_kind="PAPER")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
