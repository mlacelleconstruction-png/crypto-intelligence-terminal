"""Study 005 (LIQUIDITY): impact-cost measurement, censoring, decision rules, window rule, causality."""
import numpy as np
import pandas as pd
import pytest

from cit import study005 as s5
from cit.live import feeds

DAY = 86_400_000


def test_impact_cost_walks_the_book_by_hand():
    asks = np.array([[100.0, 5.0], [101.0, 10.0]])          # $500 at 100, $1010 at 101
    mid = 99.5
    # $1000: 5 units at 100 (= $500) + $500 / 101 units at 101
    base = 5 + 500 / 101
    want = (1000 / base - mid) / mid * 1e4
    assert feeds.impact_cost_bps(asks, mid, 1000, +1) == pytest.approx(want)
    bids = np.array([[99.0, 5.0], [98.0, 10.0]])
    base = 5 + (1000 - 495) / 98
    assert feeds.impact_cost_bps(bids, mid, 1000, -1) == pytest.approx((mid - 1000 / base) / mid * 1e4)
    assert feeds.impact_cost_bps(asks, mid, 400, +1) == pytest.approx((100 - mid) / mid * 1e4)


def test_thin_book_is_censored_not_guessed():
    asks = np.array([[100.0, 1.0]])
    assert feeds.impact_cost_bps(asks, 99.9, 1000, +1) is None


def test_book_metrics_marks_depth_beyond_the_snapshot_unknown():
    bids = [[99.99 - i * 0.001, 1.0] for i in range(10)]     # spans ~1 bp
    asks = [[100.01 + i * 0.001, 1.0] for i in range(10)]
    m = feeds.book_metrics(bids, asks, 0)
    assert m["collector"] == 2
    assert m["bid_depth_10bp"] is None and m["ask_depth_25bp"] is None and m["imbalance_10bp"] is None
    assert m["cost_buy_100k_bps"] is None                     # $1k of book cannot fill $100k
    assert m["cost_buy_1k_bps"] is None or m["cost_buy_1k_bps"] > 0


def test_verdict_rules():
    assert s5.verdict(np.full(100, 2.0)) == "ADEQUATE"
    assert s5.verdict(np.r_[np.full(80, 2.0), np.full(20, 9.0)]) == "BORDERLINE"
    assert s5.verdict(np.full(100, 4.0)) == "OPTIMISTIC"
    assert s5.verdict(np.r_[np.full(40, 1.0), np.full(60, np.inf)]) == "OPTIMISTIC"   # censored = worst


def _snaps(start, minutes, assets=("BTC", "ETH")):
    ts = start + np.arange(minutes) * 60_000
    return pd.DataFrame([{"asset": a, "ts": int(t)} for a in assets for t in ts])


def test_window_rule_needs_14_days_and_enough_snapshots():
    start = 1_796_870_000_000
    df = _snaps(start, 15 * 1440)
    w = s5.window(df, now_ms=start + 10 * DAY)
    assert not w["complete"]
    w = s5.window(df, now_ms=start + 16 * DAY)
    assert w["complete"] and not w["underpowered"]
    assert w["end_ts"] % DAY == 0 and w["end_ts"] >= start + 14 * DAY
    sparse = _snaps(start, 1000)                              # far below 10,080 per asset
    assert not s5.window(sparse, now_ms=start + 20 * DAY)["complete"]
    w = s5.window(sparse, now_ms=start + 40 * DAY)
    assert w["complete"] and w["underpowered"]


def test_analyze_refuses_before_window_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(s5, "load_v2", lambda cfg: _snaps(1_796_870_000_000, 100))
    with pytest.raises(SystemExit):
        s5.analyze(cfg=object(), now_ms=1_796_870_000_000 + 2 * DAY, write=False)


def test_snapshot_uses_only_completed_bars():
    bar_ts = np.arange(10) * 300_000
    rx = np.arange(10, dtype=float)
    # snapshot 1 ms before bar 3 closes -> bar 2 is the last completed bar
    assert s5.snapshot_rx(np.array([4 * 300_000 - 1]), bar_ts, rx, 300_000)[0] == 2
    assert s5.snapshot_rx(np.array([4 * 300_000]), bar_ts, rx, 300_000)[0] == 3
    assert np.isnan(s5.snapshot_rx(np.array([100]), bar_ts, rx, 300_000)[0])
    # perturbing a future bar's rx never changes the value seen by an earlier snapshot
    rx2 = rx.copy(); rx2[5:] = 99
    snaps = np.arange(0, 5 * 300_000, 7_000)
    np.testing.assert_array_equal(s5.snapshot_rx(snaps, bar_ts, rx, 300_000),
                                  s5.snapshot_rx(snaps, bar_ts, rx2, 300_000))


def test_adopted_cost_never_below_assumption_and_uses_high_vol_when_material():
    n = 1000
    rng = np.random.default_rng(0)
    rows = []
    for i in range(n):
        hi = i < 300
        c = 6.0 if hi else 0.5
        rows.append({"asset": "A", "ts": i * 60_000, "spread_bps": 0.1,
                     **{f"cost_{sd}_{s}_bps": c for sd in ("buy", "sell") for s in s5.SIZES},
                     **{f"{sd}_depth_{x}bp": 1e6 for sd in ("bid", "ask") for x in (5, 10, 25)}})
    df = pd.DataFrame(rows)
    rx = {"A": np.where(np.arange(n) < 300, 2.0, 1.0)}
    r = s5.analyze_frame(df, rx)
    p = r["primary"][0]
    assert r["h2_volatility"][0]["material"]
    assert p["adopted_cost_bps"] == pytest.approx(6.0)
    calm = s5.analyze_frame(df.iloc[300:], {"A": np.ones(n - 300)})["primary"][0]
    assert calm["adopted_cost_bps"] == s5.ASSUMED_COST_BPS and calm["verdict"] == "ADEQUATE"
