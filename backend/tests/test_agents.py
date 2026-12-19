"""Rule-based agents: each check on temp fixtures, alert de-duplication, isolation of failures."""
import json

import pytest

from cit import agents as ag
from cit.config import load_config

NOW = 1_797_000_000_000
DAY = ag.DAY_MS


def _ctx(tmp_path, statuses=None, events=None, **kw):
    (tmp_path / "state" / "paper").mkdir(parents=True, exist_ok=True)
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "runs").mkdir(exist_ok=True)
    return ag.Ctx(now_ms=NOW, cfg=load_config(), state=tmp_path / "state", reports=tmp_path / "reports",
                  runs=tmp_path / "runs", market_db=tmp_path / "none.db",
                  study_status=(lambda: statuses or []), recent_events=(lambda: events or []), **kw)


def _runner(ctx, **kw):
    (ctx.state / "paper" / "runner.json").write_text(json.dumps({"state": "running", "updated_ms": NOW - 5_000,
                                                                "tick": {"last_tick_ms": NOW - 60_000}, "error": None, **kw}))


def _ledger(ctx, **kw):
    led = {"strategy": "memory_match", "equity": 10_000.0, "starting_capital": 10_000.0, "started_at_ms": NOW - 10 * DAY,
           "trades": [], "open_positions": [], "decisions": [], "equity_curve": [[NOW, 10_000.0]],
           "emergency_stop": False, "halted_reason": None}
    led.update(kw)
    (ctx.state / "paper" / "ledger.json").write_text(json.dumps(led))


def _levels(fs):
    return {f["key"]: f["level"] for f in fs}


def test_data_watch_heartbeat_states(tmp_path):
    ctx = _ctx(tmp_path)
    assert _levels(ag.data_watch(ctx))["loop"] == "WARN"                     # never ran
    _runner(ctx)
    assert _levels(ag.data_watch(ctx))["loop"] == "OK"
    _runner(ctx, updated_ms=NOW - 600_000)
    assert _levels(ag.data_watch(ctx))["loop"] == "ALERT"                    # process died
    _runner(ctx, error="ValueError: unknown keys in [risk]: ['x']")
    lv = _levels(ag.data_watch(ctx))
    assert lv["loop"] == "OK" and lv["loop_error"] == "ALERT"
    _runner(ctx, state="stopped")
    assert _levels(ag.data_watch(ctx))["loop"] == "WARN"


def test_data_watch_store_freshness(tmp_path):
    from cit import db
    import pandas as pd
    ctx = _ctx(tmp_path)
    _runner(ctx)
    ctx.market_db = tmp_path / "market.db"
    db.upsert_candles(ctx.market_db, "binance_spot_live", "5m", "BTC",
                      pd.DataFrame({"ts": [NOW - 3_600_000], "open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0],
                                    "volume": [1.0], "quote_volume": [1.0], "trades": [1.0], "taker_buy_base": [0.5],
                                    "taker_buy_quote": [0.5]}))
    lv = _levels(ag.data_watch(ctx))
    assert lv["candles"] == "WARN"


def test_study_calendar_reports_progress_and_readiness(tmp_path):
    w = {"start_ts": NOW - DAY, "earliest_end_ts": NOW + 13 * DAY, "latest_end_ts": NOW + 27 * DAY, "complete": False,
         "snapshots_per_asset": {"BTC": 1400, "ETH": 1300}, "days_elapsed": 1.0}
    ctx = _ctx(tmp_path, statuses=[{"study": "005", "window": w, "data_quality": {"gaps_over_3min": {"BTC": 30}}},
                                   {"study": "006", "window": {**w, "complete": True, "end_ts": NOW - DAY}}])
    f = ag.study_calendar(ctx)
    lv = _levels(f)
    assert lv["s005"] == "INFO" and lv["s005_gaps"] == "WARN" and lv["s006"] == "ACTION"
    assert next(x for x in f if x["key"] == "s005")["data"]["min_snapshots"] == 1300
    assert lv["s012_redesign"] == "INFO"
    done = _ctx(tmp_path, statuses=[{"study": "005", "done": True, "window": {**w, "complete": True, "end_ts": NOW - DAY}}])
    assert _levels(ag.study_calendar(done))["s005"] == "OK"             # no "ready to analyse" once it has results


def test_paper_tab_gets_no_false_complete_between_close_and_results(tmp_path, monkeypatch):
    """The Paper tab reads `primary` when `complete`: a closed window without results must not say so."""
    from cit import study005
    from cit.api import main
    monkeypatch.setattr(study005, "OUT", tmp_path)
    monkeypatch.setattr(study005, "status", lambda cfg: {"window": {"complete": True, "end_ts": 1}})
    s = main._study005_status(None)
    assert s["complete"] is False and s["window_closed"] is True
    (tmp_path / "results.json").write_text('{"label": "CONFIRMATORY", "primary": []}')
    assert main._study005_status(None) == {"complete": True, "label": "CONFIRMATORY", "primary": []}


def test_paper_digest_counts_reasons(tmp_path):
    ctx = _ctx(tmp_path)
    dec = [{"ts": NOW - 1000, "status": "REJECTED", "reasons": "edge_below_costs"},
           {"ts": NOW - 2000, "status": "REJECTED", "reasons": "edge_below_costs;max_positions"},
           {"ts": NOW - 3000, "status": "ACCEPTED", "reasons": ""},
           {"ts": NOW - 3 * DAY, "status": "REJECTED", "reasons": "old"}]
    _ledger(ctx, decisions=dec, equity=9_900.0)
    f = {x["key"]: x for x in ag.paper_digest(ctx)}
    assert f["paper_24h"]["data"]["reasons"] == {"edge_below_costs": 2, "max_positions": 1}
    assert "1 accepted" in f["paper_24h"]["title"] and "−$100.00" in f["paper"]["title"]
    assert f["paper_idle"]["level"] == "INFO"


def test_risk_watch(tmp_path):
    ctx = _ctx(tmp_path)
    _ledger(ctx)
    assert _levels(ag.risk_watch(ctx)) == {"risk": "OK"}
    _ledger(ctx, equity_curve=[[1, 10_000.0], [2, 8_900.0]], halted_reason="drawdown_halt")
    (ctx.state / "risk_overrides.json").write_text(json.dumps({"emergency_stop": True}))
    ctx.recent_events = lambda: [{"kind": "live_error", "ts": NOW / 1000 - 60, "message": "boom"}]
    lv = _levels(ag.risk_watch(ctx))
    assert lv == {"estop": "ALERT", "halt": "ALERT", "dd": "WARN", "live_errors": "WARN"}


def test_research_ledger(tmp_path):
    ctx = _ctx(tmp_path)
    for n in ("001_protocol", "001_results", "002_protocol"):
        (ctx.reports / f"study_{n}.md").write_text("x")
    (ctx.runs / "test_seal.json").write_text(json.dumps([{"data_fingerprint": "abc"}]))
    (ctx.reports / "agents" / "ai").mkdir(parents=True)
    (ctx.reports / "agents" / "ai" / "2026-12-11_review.md").write_text("x")
    f = {x["key"]: x for x in ag.research_ledger(ctx)}
    assert f["studies"]["data"]["open"] == ["002"]
    assert f["seal"]["data"]["seal"] == {"abc": 1} and f["ai_drafts"]["data"]["files"] == ["2026-12-11_review.md"]


def test_run_all_isolates_failures_and_alerts_once(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path)
    _runner(ctx, error="boom")
    def broken(c):
        raise RuntimeError("bad")
    monkeypatch.setitem(ag.AGENTS, "paper_digest", ("PAPER DIGEST", broken))
    r = ag.run_all(ctx)
    a = {x["id"]: x for x in r["agents"]}
    assert a["paper_digest"]["findings"][0]["key"] == "agent_error" and a["data_watch"]["level"] == "ALERT"
    assert r["level"] == "ALERT" and r["kind"] == "RULE_BASED"
    first = ag.save(r, ctx.state, emit=False)
    assert {f["key"] for f in first} >= {"loop_error", "agent_error"}
    assert ag.save(ag.run_all(ctx), ctx.state, emit=False) == []            # same findings: no repeat alerts
    assert json.loads((ctx.state / "agents" / "latest.json").read_text())["level"] == "ALERT"
    assert "# Rule-based agent digest" in ag.markdown(r)


def test_data_watch_warns_on_battery(tmp_path):
    import json as _json
    st = tmp_path / "state" / "paper"; st.mkdir(parents=True)
    (st / "runner.json").write_text(_json.dumps({"state": "running", "updated_ms": NOW - 5_000}))
    def lv(bat):
        f = {x["key"]: x["level"] for x in ag.data_watch(_ctx(tmp_path, battery=lambda: bat))}
        return f.get("battery")
    assert lv(None) is None                       # desktop: no battery, no finding
    assert lv((80.0, True)) is None               # plugged in
    assert lv((80.0, False)) == "WARN"
    assert lv((12.0, False)) == "ALERT"
