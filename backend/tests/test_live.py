"""Phase 2: public feeds are read-only, and paper trading follows the backtest's rules exactly."""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cit.backtest.engine import run_backtest
from cit.config import load_config
from cit.data.synthetic import synthetic_frames
from cit.live import feeds
from cit.live.paper import PaperTrader
from cit.strategies import momentum_30m

STEP = 300_000
ASSETS = ["BTC", "ETH", "SOL"]


def _cfg(memory=None, **live):
    ov = {"data": {"assets": ASSETS}, "memory": memory or {}, "live": {"strategy": "momentum_30m", "bootstrap_days": 2,
                                                 "max_history_days": 10, **live}}
    return load_config(overrides=ov), ov


class Replay:
    """Serves synthetic candles as if they arrived live: only bars closed before `now`."""

    def __init__(self, frames):
        self.frames = {f"{a}USDT": f for a, f in frames.items()}
        self.now = 0

    def fetch(self, symbol, start_ms, now_ms):
        f = self.frames[symbol]
        return f[(f["ts"] >= start_ms) & (f["ts"] + STEP <= now_ms)].reset_index(drop=True)


@pytest.fixture
def replay():
    frames = synthetic_frames(ASSETS, 2000, seed=3, planted_edge=0.004)
    return Replay(frames)


def test_feed_refuses_private_or_order_endpoints():
    for url in ("https://api.binance.com/api/v3/order", "https://api.binance.com/api/v3/account",
                "https://fapi.binance.com/fapi/v1/order", "http://api.binance.com/api/v3/klines",
                "https://evil.example.com/api/v3/klines"):
        with pytest.raises(feeds.FeedError):
            feeds.public_get(url)
    with pytest.raises(feeds.FeedError):
        feeds.public_get("https://api.binance.com/api/v3/klines", {"symbol": "BTCUSDT", "signature": "x"})


def test_no_order_placement_code_anywhere():
    src = Path(__file__).resolve().parents[1] / "cit"
    pat = re.compile(r"/api/v3/order|/fapi/v1/order|X-MBX-APIKEY|hmac|api_secret|private_key|seed_phrase", re.I)
    hits = [str(p) for p in src.rglob("*.py") if pat.search(p.read_text(encoding="utf-8"))
            and p.name != "feeds.py"]
    assert hits == []
    feeds_src = (src / "live" / "feeds.py").read_text(encoding="utf-8")
    assert "requests.post" not in feeds_src and ".post(" not in feeds_src


def test_book_metrics():
    m = feeds.book_metrics([[99.99, 10], [99.9, 100]], [[100.01, 5], [100.2, 50]], 0)
    assert m["spread_bps"] == pytest.approx(2.0, rel=1e-3)
    assert m["bid_depth_10bp"] == pytest.approx(99.99 * 10 + 99.9 * 100)
    assert m["ask_depth_10bp"] == pytest.approx(100.01 * 5)
    with pytest.raises(feeds.FeedError):
        feeds.book_metrics([[101, 1]], [[100, 1]], 0)           # crossed book


def test_paper_matches_backtest_bar_for_bar(tmp_path, replay):
    cfg, ov = _cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    start_bar, end_bar = 700, 1900
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    for b in range(start_bar, end_bar):
        replay.now = int(first + (b + 1) * STEP + 5_000)       # 5 s after bar b closed
        st = tr.tick()
        assert st["state"] == "running" and st["newest_bar_ts"] == first + b * STEP
    # reference: the historical backtester over the same bars on the full panel
    from cit.data.store import build_panel
    full = build_panel({a: f for a, f in zip(ASSETS, replay.frames.values())}, STEP, "SYNTHETIC", "t",
                       now_ms=int(first + 2000 * STEP))
    cands, _ = momentum_30m(full, np.arange(start_bar, end_bar), cfg)
    bt = run_backtest(full, cands, cfg, start_bar, end_bar)
    paper = pd.DataFrame(tr.sim.trades)
    ref = bt.trades[bt.trades["exit_reason"] != "PERIOD_END"]
    assert len(ref) > 20
    cols = ["asset", "entry_ts", "exit_ts", "exit_reason", "net_pnl"]
    got = paper[paper["exit_ts"].isin(ref["exit_ts"]) | (paper["exit_ts"] <= ref["exit_ts"].max())][cols]
    pd.testing.assert_frame_equal(got.reset_index(drop=True), ref[cols].reset_index(drop=True),
                                  check_dtype=False, rtol=1e-9)
    led = json.loads((tmp_path / "paper" / "ledger.json").read_text())
    assert led["kind"] == "PAPER" and len(led["trades"]) == len(paper)


def test_stale_feed_blocks_decisions(tmp_path, replay):
    cfg, ov = _cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    replay.now = int(first + 801 * STEP)
    tr.tick()
    replay.now += 40 * 60_000                                   # no new data for 40 minutes
    replay.frames = {k: f[f["ts"] < first + 801 * STEP] for k, f in replay.frames.items()}
    n = len(tr.sim.decisions)
    st = tr.tick()
    assert st["state"] == "feed_stale" and len(tr.sim.decisions) == n


def test_missed_bars_replay_exits_but_never_decide(tmp_path, replay):
    cfg, ov = _cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    replay.now = int(first + 801 * STEP + 5000)
    tr.tick()
    replay.now = int(first + 901 * STEP + 5000)                 # offline for 100 bars
    tr.tick()
    decided_ts = {d["ts"] for d in tr.sim.decisions}
    gap = {int(first + b * STEP) for b in range(801, 900)}
    assert not (decided_ts & gap)


def test_emergency_stop_file_applies_next_bar(tmp_path, replay):
    cfg, ov = _cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    (tmp_path / "risk_overrides.json").write_text(json.dumps({"emergency_stop": True}))
    for b in range(700, 1000):
        replay.now = int(first + (b + 1) * STEP + 5000)
        tr.tick()
    acc = [d for d in tr.sim.decisions if d["status"] == "ACCEPTED"]
    stops = [d for d in tr.sim.decisions if "emergency_stop" in d.get("reasons", "")]
    assert acc == [] and len(stops) > 0 and tr.sim.trades == []


def test_restart_resumes_open_positions(tmp_path, replay):
    cfg, ov = _cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    clock = lambda: replay.now
    tr = PaperTrader(cfg, replay.fetch, now_ms=clock, state_dir=tmp_path, base_overrides=ov)
    b = 700
    while not tr.sim.positions and b < 1900:
        replay.now = int(first + (b + 1) * STEP + 5000); tr.tick(); b += 1
    assert tr.sim.positions
    snap = {a: (p.entry_ts, p.qty) for a, p in tr.sim.positions.items()}
    tr2 = PaperTrader(cfg, replay.fetch, now_ms=clock, state_dir=tmp_path, base_overrides=ov)
    assert tr2.restore()
    assert {a: (p.entry_ts, p.qty) for a, p in tr2.sim.positions.items()} == snap
    assert tr2.sim.cash == pytest.approx(tr.sim.cash)


def test_live_config_rejects_unknown_strategy():
    with pytest.raises(ValueError):
        load_config(overrides={"live": {"strategy": "yolo"}})


def test_live_memory_signals_equal_historical_engine(tmp_path, replay):
    """MEMORY computed live, bar by bar, equals the walk-forward engine on the full history."""
    from cit.data.store import build_panel
    from cit.engines.memory import MemoryEngine
    from cit.features import build_features
    cfg, ov = _cfg(memory={"calibration_min_samples": 500}, strategy="memory_match",
                   bootstrap_days=10, max_history_days=10)
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    for b in range(1500, 1530):
        replay.now = int(first + (b + 1) * STEP + 5000)
        tr.tick()
    full = build_panel({a: f for a, f in zip(ASSETS, replay.frames.values())}, STEP, "SYNTHETIC", "t",
                       now_ms=int(first + 2000 * STEP))
    fs = build_features(full, cfg.memory)
    q = np.nonzero((fs.t >= 1500) & (fs.t < 1530))[0]
    ref = MemoryEngine(fs, cfg.memory).evaluate(q)
    ref["ts"] = full.ts[ref["t"].to_numpy()]
    got = tr.mem_cache[tr.mem_cache["ts"].isin(ref["ts"])].sort_values(["ts", "asset"]).reset_index(drop=True)
    ref = ref.sort_values(["ts", "asset"]).reset_index(drop=True)
    assert len(got) == len(ref) > 50
    np.testing.assert_allclose(got["exp_ret"], ref["exp_ret"], rtol=1e-9)
    assert (got["cls"].to_numpy() == ref["cls"].to_numpy()).all()
    strat = [d for d in tr.sim.decisions if d.get("source") == "STRATEGY"]
    assert len(strat) + len([d for d in tr.sim.decisions if d.get("source") != "STRATEGY"]) > 0
    assert tr.calibrator is not None and tr.cal_fit_ts <= int(first + 1529 * STEP)


def test_status_write_survives_a_locked_target(tmp_path, monkeypatch):
    """Windows refuses os.replace while a reader holds the file; the loop must not crash."""
    from pathlib import Path
    from cit.live import __main__ as runner
    calls = {"n": 0}
    real = Path.replace

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(5, "Access is denied")
        return real(self, target)
    monkeypatch.setattr(Path, "replace", flaky)
    p = tmp_path / "runner.json"
    assert runner._status(p, state="running")
    assert json.loads(p.read_text())["state"] == "running"
    monkeypatch.setattr(Path, "replace", lambda self, t: (_ for _ in ()).throw(PermissionError(5, "denied")))
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    assert runner._status(p, state="stopped") is False          # skipped, not raised


# ----------------------------------------------------------------------------- rule strategies in paper
RULE = {"conditions": [{"feature": "return_pct", "param": 15, "op": ">", "value": 0.4}], "cost_filter": False}


def _rule_cfg(spec=RULE, memory=None):
    ov = {"data": {"assets": ASSETS}, "memory": memory or {},
          "strategy": {"name": "rules", "rules": json.dumps(spec), "hold_bars": 6},
          "live": {"strategy": "rules", "bootstrap_days": 2, "max_history_days": 10}}
    return load_config(overrides=ov), ov


def test_paper_rule_strategy_matches_backtest_bar_for_bar(tmp_path, replay):
    from cit.backtest.engine import run_backtest as rb
    from cit.data.store import build_panel
    from cit.rules import rules_strategy
    cfg, ov = _rule_cfg()
    trade = ["BTC", "SOL"]
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov,
                     trade_assets=trade)
    for b in range(700, 1900):
        replay.now = int(first + (b + 1) * STEP + 5_000)
        tr.tick()
    # reference: the backtester on the same history, restricted to the traded assets
    ref_panel = build_panel(dict(tr.frames), STEP, "SYNTHETIC", "t", now_ms=replay.now).select_assets(trade)
    t0 = int(np.searchsorted(ref_panel.ts, first + 700 * STEP))
    t1 = int(np.searchsorted(ref_panel.ts, first + 1900 * STEP))
    cands, _ = rules_strategy(ref_panel, np.arange(t0, t1), cfg)
    bt = rb(ref_panel, cands, cfg, t0, t1)
    ref = bt.trades[bt.trades["exit_reason"] != "PERIOD_END"]
    paper = pd.DataFrame(tr.sim.trades)
    assert len(ref) > 10 and set(paper["asset"]) <= set(trade)
    cols = ["asset", "entry_ts", "exit_ts", "exit_reason", "net_pnl"]
    got = paper[paper["exit_ts"] <= ref["exit_ts"].max()][cols]
    pd.testing.assert_frame_equal(got.reset_index(drop=True), ref[cols].reset_index(drop=True),
                                  check_dtype=False, rtol=1e-9)
    led = json.loads((tmp_path / "paper" / "ledger.json").read_text())
    assert led["strategy"] == "rules" and led["trade_assets"] == trade and led["strategy_key"]


def test_switching_strategy_archives_the_ledger(tmp_path, replay):
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    replay.now = int(first + 801 * STEP + 5_000)
    cfg, ov = _cfg()
    a = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    a.tick()
    same = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov)
    assert same.restore()                                    # same strategy resumes
    led = json.loads((tmp_path / "paper" / "ledger.json").read_text())
    led.pop("strategy_key")                                  # ledgers written before this change
    (tmp_path / "paper" / "ledger.json").write_text(json.dumps(led))
    assert PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov).restore()
    rcfg, rov = _rule_cfg()
    b = PaperTrader(rcfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=rov)
    assert not b.restore()                                   # different strategy: fresh ledger
    assert not (tmp_path / "paper" / "ledger.json").exists()
    assert len(list((tmp_path / "paper" / "archive").glob("*-momentum_30m.json"))) == 1


def test_saved_strategy_cannot_change_costs_risk_or_data_in_paper():
    from cit.live.paper import trader_overrides
    ov, assets = trader_overrides({"overrides": {
        "strategy": {"name": "rules", "rules": json.dumps(RULE)}, "execution": {"fee_bps": 0.0},
        "risk": {"max_drawdown_frac": 0.9}, "data": {"assets": ["SOL"], "days": 5}, "memory": {"k": 20}}})
    assert set(ov) == {"strategy", "memory", "live"} and ov["live"] == {"strategy": "rules"} and assets == ["SOL"]
    cfg = load_config(overrides=ov)
    assert cfg.execution.fee_bps == load_config().execution.fee_bps
    with pytest.raises(ValueError):
        trader_overrides({"overrides": {"strategy": {"name": "yolo"}}})
    with pytest.raises(ValueError):
        load_config(overrides={"live": {"strategy": "rules"}})          # needs a rule spec


def test_paper_rule_with_memory_condition_runs(tmp_path, replay):
    spec = {"conditions": [{"feature": "memory_up", "op": ">=", "value": 1}], "cost_filter": False}
    cfg, ov = _rule_cfg(spec, memory={"min_bank_size": 300, "calibration_min_samples": 300})
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov,
                     trade_assets=["ETH"])
    for b in range(900, 960):
        replay.now = int(first + (b + 1) * STEP + 5_000)
        tr.tick()
    assert "exp_ret_cal" in tr.mem_cache and len(tr.mem_latest) == 3
    assert all(d["asset"] == "ETH" for d in tr.sim.decisions)


def test_paper_rule_exits_match_backtest_bar_for_bar(tmp_path, replay):
    from cit.backtest.engine import run_backtest as rb
    from cit.data.store import build_panel
    from cit.rules import exit_mask, parse_spec, rules_strategy
    spec = {"any_of": [[{"feature": "return_pct", "param": 15, "op": ">", "value": 0.4}],
                       [{"feature": "rsi", "param": 14, "op": "<", "value": 25}]],
            "exit_any_of": [[{"feature": "rsi", "param": 14, "op": ">", "value": 55}]], "cost_filter": False}
    cfg, ov = _rule_cfg(spec)
    trade = ["BTC", "SOL"]
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov,
                     trade_assets=trade)
    for b in range(700, 1500):
        replay.now = int(first + (b + 1) * STEP + 5_000)
        tr.tick()
        if b == 1100:                                            # restart mid-run: pending exits survive
            tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path,
                             base_overrides=ov, trade_assets=trade)
            assert tr.restore()
    ref_panel = build_panel(dict(tr.frames), STEP, "SYNTHETIC", "t", now_ms=replay.now).select_assets(trade)
    t0 = int(np.searchsorted(ref_panel.ts, first + 700 * STEP))
    t1 = int(np.searchsorted(ref_panel.ts, first + 1500 * STEP))
    cands, _ = rules_strategy(ref_panel, np.arange(t0, t1), cfg)
    bt = rb(ref_panel, cands, cfg, t0, t1, exit_mask=exit_mask(ref_panel, parse_spec(cfg.strategy.rules)))
    ref = bt.trades[bt.trades["exit_reason"] != "PERIOD_END"]
    paper = pd.DataFrame(tr.sim.trades)
    assert (ref["exit_reason"] == "RULE").sum() > 5
    cols = ["asset", "entry_ts", "exit_ts", "exit_reason", "net_pnl"]
    got = paper[paper["exit_ts"] <= ref["exit_ts"].max()][cols]
    pd.testing.assert_frame_equal(got.reset_index(drop=True), ref[cols].reset_index(drop=True),
                                  check_dtype=False, rtol=1e-9)
