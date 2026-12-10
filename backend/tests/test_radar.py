"""RADAR: causal, honest costs, explicit tradeability, correct rankings."""
import numpy as np
import pandas as pd
import pytest

from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.engines import radar

STEP = 300_000
START = 1_700_000_100_000 // STEP * STEP


def _panel(T=900, seed=0, assets=("A", "B", "C")):
    rng = np.random.default_rng(seed)
    frames = {}
    for a in assets:
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, T)))
        qv = rng.uniform(1e5, 2e5, T)
        frames[a] = pd.DataFrame({"ts": START + STEP * np.arange(T, dtype="int64"), "open": c, "high": c * 1.001,
                                  "low": c * 0.999, "close": c, "volume": qv / c, "quote_volume": qv, "trades": 1.0,
                                  "taker_buy_base": np.nan, "taker_buy_quote": qv * rng.uniform(0.3, 0.7, T)})
    return build_panel(frames, STEP, KIND_SYNTHETIC, "test", now_ms=START + STEP * (T + 1))


def _now(p, t):
    return int(p.ts[t]) + STEP + 10_000


def _book(ts, cb=1.0, cs=1.0):
    return {"ts": ts, "spread_bps": 0.5, "cost_buy_1k_bps": cb, "cost_sell_1k_bps": cs,
            "bid_depth_10bp": 1e6, "ask_depth_10bp": 1e6, "imbalance_10bp": 0.0}


def _row(res, a):
    return next(r for r in res["rows"] if r["asset"] == a)


def test_scan_is_causal_under_future_perturbation():
    p = _panel()
    t = 700
    cfg = load_config()
    before = radar.scan(p, t, cfg, _now(p, t))
    for arr in (p.close, p.open, p.high, p.low, p.quote_volume, p.taker_buy_quote):
        arr[t + 1:] *= 1.7
    after = radar.scan(p, t, cfg, _now(p, t))
    assert before == after


def test_measured_cost_used_only_when_book_is_fresh():
    p = _panel()
    t, cfg = 800, load_config()
    now = _now(p, t)
    res = radar.scan(p, t, cfg, now, books={"A": _book(now - 30_000, 1.0, 3.0), "B": _book(now - 600_000),
                                            "C": _book(now - 30_000, None, 1.0)})
    a, b, c = _row(res, "A"), _row(res, "B"), _row(res, "C")
    assert a["cost_source"] == "MEASURED" and a["round_trip_bps"] == pytest.approx(2 * (cfg.execution.fee_bps + 2.0))
    assumed = cfg.execution.half_spread_bps + cfg.execution.slippage_bps
    assert b["cost_source"] == "ASSUMED" and "BOOK_STALE" in b["flags"] and b["cost_side_bps"] == assumed
    assert "THIN_BOOK" in c["flags"] and c["cost_source"] == "ASSUMED"


def test_tradeable_needs_match_edge_after_costs_long_and_healthy_data():
    p = _panel()
    t, cfg = 800, load_config()
    now = _now(p, t)
    books = {a: _book(now - 30_000) for a in ("A", "B", "C")}
    mem = {"A": {"cls": "MATCH", "direction": 1, "exp_ret": 0.001, "exp_ret_cal": 0.0050},   # 50 bp - 22 bp
           "B": {"cls": "MATCH", "direction": 1, "exp_ret": 0.009, "exp_ret_cal": 0.0020},   # 20 bp < 22 bp
           "C": {"cls": "SPLIT", "direction": -1, "exp_ret": -0.01, "exp_ret_cal": -0.0090}}
    res = radar.scan(p, t, cfg, now, memory=mem, books=books)
    a, b, c = _row(res, "A"), _row(res, "B"), _row(res, "C")
    assert a["edge_after_costs_bps"] == pytest.approx(50 - 22) and a["tradeable"] and a["expected_ret_source"] == "CALIBRATED"
    assert not b["tradeable"] and b["not_tradeable_because"] == ["edge_below_costs"]       # calibrated, not raw 90 bp
    assert not c["tradeable"] and {"memory_split", "short_not_allowed"} <= set(c["not_tradeable_because"])
    assert res["tradeable"] == ["A"]
    assert [r["asset"] for r in res["rows"]][0] == "A" and a["opportunity_rank"] == 1
    stale = radar.scan(p, t, cfg, now + 3_600_000, memory=mem, books=books)
    assert not _row(stale, "A")["tradeable"] and "STALE_DATA" in _row(stale, "A")["flags"]


def test_activity_percentile_by_hand_and_driver():
    p = _panel()
    t, cfg = 850, load_config()
    p.quote_volume[t - 5:t + 1, 1] *= 20                         # volume surge on B only
    res = radar.scan(p, t, cfg, _now(p, t))
    b = _row(res, "B")
    assert b["activity_driver"] == "volume" and b["activity"] == 1.0 and "VOLUME_SURGE" in b["flags"]
    assert b["activity_rank"] == 1
    from cit.engines.momentum import momentum_features
    vx = momentum_features(p).vx[:, 0]
    hist = vx[:t][np.isfinite(vx[:t])]
    a = _row(res, "A")
    assert a["activity_pct"]["volume"] == pytest.approx(round(float((hist < vx[t]).mean()), 4))
    pcts = [v for v in a["activity_pct"].values() if v is not None]
    assert a["activity"] == pytest.approx(max(pcts) ** len(pcts), abs=1e-3)


def test_activity_of_ordinary_bars_is_centred():
    """On pure noise the overall activity score should average ~0.5 (not ~0.8 as a raw max would)."""
    p = _panel(T=1600, seed=5)
    cfg = load_config()
    vals = [r["activity"] for t in range(1000, 1600, 25) for r in radar.scan(p, t, cfg, _now(p, t))["rows"]]
    assert 0.38 < float(np.mean(vals)) < 0.62


def test_activity_needs_enough_history():
    p = _panel(T=400)
    res = radar.scan(p, 399, load_config(), _now(p, 399))
    assert all(r["activity"] is None for r in res["rows"])


def test_scan_is_read_only():
    """RADAR runs inside the paper loop; it must not modify the panel or its inputs."""
    import copy
    p = _panel()
    t, cfg = 800, load_config()
    now = _now(p, t)
    mem = {"A": {"cls": "MATCH", "direction": 1, "exp_ret": 0.001, "exp_ret_cal": 0.002}}
    books = {"A": _book(now - 30_000)}
    snap = [a.copy() for a in (p.open, p.high, p.low, p.close, p.volume, p.quote_volume, p.taker_buy_quote)]
    mem0, books0 = copy.deepcopy(mem), copy.deepcopy(books)
    radar.scan(p, t, cfg, now, memory=mem, books=books)
    for a, b in zip(snap, (p.open, p.high, p.low, p.close, p.volume, p.quote_volume, p.taker_buy_quote)):
        np.testing.assert_array_equal(a, b)
    assert mem == mem0 and books == books0
