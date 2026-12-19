"""Rule-based research agents — deterministic watchers that never act.

    python -m cit.agents run       # run all agents, print findings, save state/agents/latest.json
    python -m cit.agents digest    # also write reports/agents/rule_digest_<date>.md

Each agent reads files the system already writes (paper ledger and heartbeat, market.db, the event
log, reports/, runs/test_seal.json) and returns findings. They never place orders, never change a
config, strategy or GUARDIAN rule, and never compute a statistic a pre-registered study forbids
(studies 005/006 are read through their own `status()`, which reports progress only). No LLM.

AI-written drafts from the Claude Code research skills live in reports/agents/ai/ and are only
listed here; nothing on the decision path reads them.
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import ROOT, Config, load_config

STATE = ROOT / "state"
REPORTS = ROOT / "reports"
AGENT_STATE = STATE / "agents"
AI_DRAFTS = REPORTS / "agents" / "ai"
LEVELS = ("OK", "INFO", "ACTION", "WARN", "ALERT")          # increasing severity
HOUR_MS, DAY_MS = 3_600_000, 86_400_000
HEARTBEAT_STALE_S = 120
SNAPSHOT_STALE_S = 300
CANDLE_STALE_S = 900
FORWARD_FROM_MS = 1_796_947_200_000                       # 2026-12-11 00:00 UTC: study 013 evaluation range starts
FORWARD_TARGET_DAYS = 90


@dataclass
class Ctx:
    now_ms: int
    cfg: Config
    state: Path = STATE
    reports: Path = REPORTS
    runs: Path = ROOT / "runs"
    market_db: Path | None = None
    study_status: Callable[[], list[dict]] | None = None
    recent_events: Callable[[], list[dict]] | None = None
    battery: Callable[[], tuple[float, bool] | None] | None = None   # (percent, plugged in); None = no battery


BATTERY_ALERT_PCT = 20


def read_battery() -> tuple[float, bool] | None:
    """(percent, plugged in) from the OS, or None on a desktop / when psutil is missing."""
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:
        return None
    return None if b is None else (float(b.percent), bool(b.power_plugged))


def finding(key: str, level: str, title: str, detail: str = "", **data) -> dict:
    assert level in LEVELS
    return {"key": key, "level": level, "title": title, "detail": detail, "data": data}


def _json(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def _ago(ms: float) -> str:
    s = ms / 1000
    return f"{s:.0f} s" if s < 120 else f"{s / 60:.0f} min" if s < 7200 else f"{s / 3600:.1f} h"


def _date(ms: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


# ----------------------------------------------------------------------------- agents
def data_watch(ctx: Ctx) -> list[dict]:
    """Is data flowing? Paper-loop heartbeat and errors, snapshot and live-candle freshness."""
    out = []
    r = _json(ctx.state / "paper" / "runner.json")
    if r is None:
        out.append(finding("loop", "WARN", "Paper loop has never run", "No heartbeat file; studies 005/006 collect no data."))
    else:
        age = ctx.now_ms - r.get("updated_ms", 0)
        if r.get("state") != "running":
            out.append(finding("loop", "WARN", "Paper loop is stopped",
                               f"Stopped {_ago(age)} ago. Studies 005/006 collect no order-book data while it is off."))
        elif age > HEARTBEAT_STALE_S * 1000:
            out.append(finding("loop", "ALERT", "Paper loop heartbeat is stale",
                               f"Last heartbeat {_ago(age)} ago: the process has probably died. Restart it from the Paper tab."))
        else:
            tick = r.get("tick") or {}
            last = tick.get("last_tick_ms")
            out.append(finding("loop", "OK", "Paper loop running",
                               f"Heartbeat {_ago(age)} ago; " +
                               (f"last paper tick {_ago(ctx.now_ms - last)} ago." if last else "no paper tick yet (starting up).")))
        b = ctx.battery() if ctx.battery else None
        if b is not None and not b[1]:
            low = b[0] < BATTERY_ALERT_PCT
            out.append(finding("battery", "ALERT" if low else "WARN",
                               f"PC is on battery ({b[0]:.0f}%)",
                               "Plug it in: at critical battery Windows forces sleep and data collection stops "
                               "(2026-12-11: 61-minute gap in the study 005/006 snapshots).", percent=b[0]))
        if r.get("error"):
            out.append(finding("loop_error", "ALERT", "Paper loop reports an error",
                               f"{r['error']}. Paper ticks fail until this is fixed (a config change made while the "
                               "loop runs needs a restart).", error=r["error"]))
    if ctx.market_db is None or not ctx.market_db.exists():
        out.append(finding("store", "WARN", "No live market store", "data/live/market.db does not exist yet."))
        return out
    from .db import store_status
    st = store_status(ctx.market_db)
    for s in st.get("snapshots", []):
        if s["kind"] not in ("orderbook", "derivatives"):
            continue
        age = ctx.now_ms - int(s["last_ts"])
        if age > SNAPSHOT_STALE_S * 1000:
            out.append(finding(f"snap_{s['kind']}", "WARN", f"{s['kind']} snapshots are stale",
                               f"Newest {s['kind']} snapshot is {_ago(age)} old (expected about one per minute).",
                               rows=s["rows"]))
    live = [c for c in st.get("candles", []) if c["source"] == "binance_spot_live"]
    stale = sorted(c["asset"] for c in live if ctx.now_ms - int(c["last_ts"]) > CANDLE_STALE_S * 1000)
    if stale:
        out.append(finding("candles", "WARN", "Live candles are stale", f"No new 5m candle for over 15 min: {', '.join(stale)}.",
                           assets=stale))
    if not [f for f in out if f["level"] in ("WARN", "ALERT")]:
        n = sum(s["rows"] for s in st.get("snapshots", []))
        out.append(finding("store", "OK", "Market data is fresh", f"{n:,} snapshots and {len(live)} live candle series stored."))
    return out


def study_calendar(ctx: Ctx) -> list[dict]:
    """When can the waiting studies run? Progress only (no statistics)."""
    out = []
    statuses = ctx.study_status() if ctx.study_status else []
    for s in statuses:
        w, sid = s.get("window") or {}, s.get("study")
        if not w.get("start_ts"):
            out.append(finding(f"s{sid}", "INFO", f"Study {sid}: no data yet", w.get("reason", "")))
            continue
        if s.get("done"):
            out.append(finding(f"s{sid}", "OK", f"Study {sid} analysed", f"Results: reports/study_{sid}/results.json."))
            continue
        if w.get("complete"):
            out.append(finding(f"s{sid}", "ACTION", f"Study {sid} window closed: ready to analyse",
                               f"Window ended {_date(w['end_ts'])}{' (UNDERPOWERED)' if w.get('underpowered') else ''}. "
                               f"The scheduled task analyses it by itself (hourly from 2026-12-25 00:30 local time).", end_ts=w["end_ts"]))
            continue
        per = w.get("snapshots_per_asset") or {}
        low = min(per.values()) if per else 0
        out.append(finding(f"s{sid}", "INFO", f"Study {sid} collecting: {w.get('days_elapsed', 0):.1f} of ≥14 days",
                           f"Earliest close {_date(w['earliest_end_ts'])}, latest {_date(w['latest_end_ts'])}. "
                           f"Fewest snapshots for one asset: {low:,} of the 10,080 required.",
                           earliest_end_ts=w["earliest_end_ts"], min_snapshots=low))
        gaps = (s.get("data_quality") or {}).get("gaps_over_3min") or {}
        worst = max(gaps.values()) if gaps else 0
        if worst > 24:
            out.append(finding(f"s{sid}_gaps", "WARN", f"Study {sid}: many collection gaps",
                               f"Up to {worst} gaps over 3 minutes for one asset. Keep the PC awake and the loop running.",
                               gaps=gaps))
    days = max(0.0, (ctx.now_ms - FORWARD_FROM_MS) / DAY_MS)
    ready = days >= FORWARD_TARGET_DAYS + 1                   # fetch allowed from the day after the range ends
    out.append(finding("s012_redesign", "ACTION" if ready else "INFO",
                       f"Study 013 (toxicity veto): {min(days, FORWARD_TARGET_DAYS):.0f} of {FORWARD_TARGET_DAYS} forward days",
                       (f"Its range is complete. Fetch forward_2027q1 and run study 013 once (see its protocol)."
                        if ready else
                        f"Pre-registered; its evaluation range ends {_date(FORWARD_FROM_MS + FORWARD_TARGET_DAYS * DAY_MS)}, "
                        f"fetch and run from {_date(FORWARD_FROM_MS + (FORWARD_TARGET_DAYS + 1) * DAY_MS)}. "
                        "No statistic on this range before then."), days=round(days, 1)))
    return out


def paper_digest(ctx: Ctx) -> list[dict]:
    """What did paper trading do? Equity, trades, and why signals were rejected."""
    led = _json(ctx.state / "paper" / "ledger.json")
    if not led:
        return [finding("paper", "INFO", "No paper ledger yet")]
    out = []
    pnl = led["equity"] - led["starting_capital"]
    trades = led.get("trades") or []
    week = [t for t in trades if int(t.get("exit_ts", 0)) >= ctx.now_ms - 7 * DAY_MS]
    days = (ctx.now_ms - led["started_at_ms"]) / DAY_MS
    out.append(finding("paper", "INFO", f"Paper {led['strategy']}: {'+' if pnl >= 0 else '−'}${abs(pnl):,.2f} "
                       f"over {days:.1f} days",
                       f"{len(trades)} trades in total, {len(week)} closed in the last 7 days, "
                       f"{len(led.get('open_positions') or [])} open.", net_pnl=pnl, trades=len(trades)))
    dec = [d for d in led.get("decisions") or [] if int(d.get("ts", 0)) >= ctx.now_ms - DAY_MS]
    if dec:
        reasons = Counter(r for d in dec if d["status"] == "REJECTED" for r in str(d.get("reasons", "")).split(";") if r)
        acc = sum(d["status"] == "ACCEPTED" for d in dec)
        top = ", ".join(f"{k} ({v})" for k, v in reasons.most_common(3)) or "none"
        out.append(finding("paper_24h", "INFO", f"Last 24 h: {len(dec)} decisions, {acc} accepted",
                           f"Top rejection reasons: {top}.", reasons=dict(reasons)))
    if days >= 7 and not week:
        out.append(finding("paper_idle", "INFO", "No paper trades in 7 days",
                           "Every signal was rejected or none fired. Expected for strategies without a measured edge "
                           "after costs; not a fault."))
    return out


def risk_watch(ctx: Ctx) -> list[dict]:
    """Is anything near a GUARDIAN limit, halted, or erroring?"""
    out = []
    led = _json(ctx.state / "paper" / "ledger.json") or {}
    ov = _json(ctx.state / "risk_overrides.json") or {}
    if ov.get("emergency_stop") or led.get("emergency_stop"):
        out.append(finding("estop", "ALERT", "Emergency stop is ON", "GUARDIAN refuses every new entry until it is cleared."))
    if led.get("halted_reason"):
        out.append(finding("halt", "ALERT", f"GUARDIAN halted paper trading: {led['halted_reason']}"))
    eq = [e[1] for e in led.get("equity_curve") or []]
    if eq:
        peak = max(eq)
        dd = (peak - eq[-1]) / peak if peak > 0 else 0.0
        lim = ctx.cfg.risk.max_drawdown_frac
        if dd >= 2 / 3 * lim:
            out.append(finding("dd", "WARN", f"Paper drawdown {dd:.1%} (halt at {lim:.0%})",
                               "GUARDIAN halts new entries at the limit.", drawdown=dd))
    dec = [d for d in led.get("decisions") or [] if int(d.get("ts", 0)) >= ctx.now_ms - DAY_MS]
    stale = sum("invalid_or_stale_data" in str(d.get("reasons", "")) for d in dec)
    if stale > 10:
        out.append(finding("stale_rej", "WARN", f"{stale} signals rejected for stale or invalid data in 24 h",
                           "Points at a feed problem rather than the strategy."))
    evs = ctx.recent_events() if ctx.recent_events else []
    errs = [e for e in evs if e.get("kind") == "live_error" and e.get("ts", 0) * 1000 >= ctx.now_ms - DAY_MS]
    if errs:
        out.append(finding("live_errors", "WARN", f"{len(errs)} live-loop errors in 24 h",
                           f"Latest: {errs[-1].get('message', '')[:200]}", count=len(errs)))
    if not out:
        out.append(finding("risk", "OK", "No risk limit is close", "No halt, emergency stop, drawdown or feed alarm."))
    return out


def research_ledger(ctx: Ctx) -> list[dict]:
    """Which studies are open, how the sealed test splits have been used, and AI drafts on file."""
    out = []
    proto = {m.group(1) for p in ctx.reports.glob("study_*_protocol.md") if (m := re.match(r"study_(\d+)_protocol", p.stem))}
    done = {m.group(1) for p in ctx.reports.glob("study_*_results.md") if (m := re.match(r"study_(\d+)_results", p.stem))}
    pending = sorted(proto - done)
    out.append(finding("studies", "INFO", f"{len(done)} studies reported, {len(pending)} open",
                       f"Open (protocol committed, no results yet): {', '.join(pending) or 'none'}.", open=pending))
    seal = _json(ctx.runs / "test_seal.json") or []
    if seal:
        by = Counter(x["data_fingerprint"] for x in seal)
        out.append(finding("seal", "INFO", f"Sealed test splits used: {len(by)} dataset(s)",
                           "; ".join(f"{fp}: {n} unsealing(s)" for fp, n in by.items()) +
                           ". A used test split is no longer a holdout.", seal=dict(by)))
    drafts = sorted((ctx.reports / "agents" / "ai").glob("*.md")) if (ctx.reports / "agents" / "ai").exists() else []
    if drafts:
        out.append(finding("ai_drafts", "INFO", f"{len(drafts)} AI-written draft(s) on file",
                           f"Newest: {drafts[-1].name}. Drafts are suggestions, never results.", files=[d.name for d in drafts]))
    return out


AGENTS: dict[str, tuple[str, Callable[[Ctx], list[dict]]]] = {
    "data_watch": ("DATA WATCH", data_watch),
    "study_calendar": ("STUDY CALENDAR", study_calendar),
    "paper_digest": ("PAPER DIGEST", paper_digest),
    "risk_watch": ("RISK WATCH", risk_watch),
    "research_ledger": ("RESEARCH LEDGER", research_ledger),
}


# ----------------------------------------------------------------------------- running
def default_ctx(now_ms: int | None = None) -> Ctx:
    from . import events, study005, study006
    from .live import recorder
    cfg = load_config()
    return Ctx(now_ms=now_ms or int(time.time() * 1000), cfg=cfg, market_db=recorder.market_db(cfg),
               study_status=lambda: [{**m.status(cfg), "done": (m.OUT / "results.json").exists()} for m in (study005, study006)],
               recent_events=lambda: events.recent(0, 500), battery=read_battery)


def run_all(ctx: Ctx) -> dict:
    res = []
    for aid, (name, fn) in AGENTS.items():
        try:
            f = fn(ctx)
        except Exception as e:                       # one broken agent must not hide the others
            f = [finding("agent_error", "WARN", f"{name} failed", f"{type(e).__name__}: {e}")]
        for x in f:
            x["agent"] = aid
        worst = max((LEVELS.index(x["level"]) for x in f), default=0)
        res.append({"id": aid, "name": name, "level": LEVELS[worst], "findings": f})
    worst = max((LEVELS.index(a["level"]) for a in res), default=0)
    return {"generated_ms": ctx.now_ms, "kind": "RULE_BASED", "level": LEVELS[worst], "agents": res}


def new_alerts(prev: dict | None, cur: dict) -> list[dict]:
    """ACTION/WARN/ALERT findings that were not raised (with the same key and level) last time."""
    seen = {(f["agent"], f["key"], f["level"]) for a in (prev or {}).get("agents", []) for f in a["findings"]}
    return [f for a in cur["agents"] for f in a["findings"]
            if f["level"] in ("ACTION", "WARN", "ALERT") and (f["agent"], f["key"], f["level"]) not in seen]


def save(result: dict, state: Path = STATE, emit: bool = True) -> list[dict]:
    """Write state/agents/latest.json and log newly raised findings to the event log."""
    d = state / "agents"
    d.mkdir(parents=True, exist_ok=True)
    prev = _json(d / "latest.json")
    fresh = new_alerts(prev, result)
    import os
    tmp = d / f"latest.{os.getpid()}.tmp"                # the loop and the API may both write
    tmp.write_text(json.dumps(result, indent=1, default=str))
    for attempt in range(20):                            # Windows: replace fails while a reader holds it
        try:
            tmp.replace(d / "latest.json")
            break
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
    else:
        tmp.unlink(missing_ok=True)
    if emit and fresh:
        from . import events
        for f in fresh:
            events.emit("AGENTS", f"agent_{f['level'].lower()}", f"{AGENTS[f['agent']][0]}: {f['title']}",
                        agent=f["agent"], key=f["key"], detail=f["detail"])
    return fresh


def markdown(result: dict) -> str:
    ts = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(result["generated_ms"] / 1000))
    lines = [f"# Rule-based agent digest — {ts}", "",
             "*Deterministic checks (`cit/agents.py`). Not AI-written; reports facts, recommends nothing on its own.*", ""]
    for a in result["agents"]:
        lines.append(f"## {a['name']} — {a['level']}")
        for f in a["findings"]:
            lines.append(f"- **[{f['level']}] {f['title']}**" + (f" — {f['detail']}" if f["detail"] else ""))
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    cmd = (argv or sys.argv[1:] or ["run"])[0]
    if cmd not in ("run", "digest"):
        raise SystemExit("usage: python -m cit.agents run|digest")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")      # Windows consoles default to cp1252
    res = run_all(default_ctx())
    save(res)
    print(markdown(res))
    if cmd == "digest":
        p = REPORTS / "agents" / f"rule_digest_{_date(res['generated_ms'])}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(markdown(res), encoding="utf-8")
        print(f"written {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
