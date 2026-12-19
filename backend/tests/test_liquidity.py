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


# -- Amendment 1 (2026-12-11): safeguards and exploratory reporting ------------------------------
def _cost_frame(n_days=4, per_day=200, cost=1.0, asset="A"):
    rows = []
    for i in range(n_days * per_day):
        ts = 1_796_860_800_000 + (i // per_day) * DAY + (i % per_day) * 60_000
        rows.append({"asset": asset, "ts": ts, "spread_bps": 0.1,
                     **{c: cost + (i % 7) * 0.1 for c in s5.COST_COLS},
                     **{f"{sd}_depth_{x}bp": 1e6 for sd in ("bid", "ask") for x in (5, 10, 25)}})
    return pd.DataFrame(rows)


def test_analyze_runs_once(tmp_path, monkeypatch):
    monkeypatch.setattr(s5, "OUT", tmp_path)
    monkeypatch.setattr(s5, "load_v2", lambda cfg: _snaps(1_796_870_000_000, 100))
    (tmp_path / "results.json").write_text("{}")
    with pytest.raises(SystemExit, match="run once"):
        s5.analyze(cfg=object(), now_ms=1_796_870_000_000 + 40 * DAY, write=True)


def test_fingerprint_is_order_free_and_detects_changes():
    df = _cost_frame()
    cols = ["asset", "ts", *s5.COST_COLS]
    fp = s5.fingerprint(df, cols)
    assert fp == s5.fingerprint(df.sample(frac=1, random_state=1), cols)
    df2 = df.copy(); df2.loc[5, "cost_buy_1k_bps"] += 0.01
    assert fp != s5.fingerprint(df2, cols)


def test_h2_reports_difference_and_decision_relevance():
    n = 1000
    tiny = _cost_frame(n_days=5, per_day=200, cost=0.1)          # 0.1-0.7 bp everywhere
    tiny.loc[:299, s5.COST_COLS] = 0.9                             # x ~3 in high vol, still far below 3 bp
    rx = {"A": np.where(np.arange(n) < 300, 2.0, 1.0)}
    h2 = s5.analyze_frame(tiny, rx)["h2_volatility"][0]
    assert h2["material"] and not h2["decision_relevant"]          # big ratio, cannot move the cost
    assert h2["diff_bps"] == pytest.approx(0.9 - h2["median_normal_bps"])
    assert h2["high_vol_days"] == 2                                # rows 0-299 span days 0 and 1


def test_day_block_ci_brackets_and_is_reproducible():
    df = _cost_frame(n_days=6)
    p = s5.analyze_frame(df, None)["primary"][0]
    ci = p["exploratory_day_block_ci90"]
    assert ci["days"] == 6 and ci["median_bps"][0] <= p["median_bps"] <= ci["median_bps"][1]
    assert ci == s5.analyze_frame(df, None)["primary"][0]["exploratory_day_block_ci90"]
    assert p["verdict"] == s5.verdict(s5.side_costs(df, "1k"))     # verdict unchanged by reporting


# -- Amendment 2 (2026-12-19): code corrected to the protocol, and safeguards ----------------------
def test_unfillable_high_vol_median_is_material():
    """Censored = +inf, so an infinite ratio is > 1.5 (the code used to call it not material)."""
    n = 1000
    df = _cost_frame(n_days=5, per_day=200, cost=0.5)
    rx = {"A": np.where(np.arange(n) < 300, 2.0, 1.0)}
    both = [c for c in s5.COST_COLS if c.endswith("_1k_bps")]
    df.loc[:150, both] = np.nan                                    # 151 of 300 high-vol snapshots censored
    r = s5.analyze_frame(df, rx)
    h2, p = r["h2_volatility"][0], r["primary"][0]
    assert h2["material"] and h2["decision_relevant"] and h2["high_vol_median_censored"]
    assert h2["ratio"] is None and p["adopted_cost_bps"] is None    # +inf is written as null
    df.loc[300:, both] = np.nan                                    # normal median infinite too: no ratio
    assert not s5.analyze_frame(df, rx)["h2_volatility"][0]["material"]


def test_a_cut_short_candle_download_is_refused():
    step = 300_000
    lo, last = 1_796_860_800_000 + 7, 1_796_860_800_000 + 20 * DAY - 1
    ts = np.arange(1_796_860_800_000 + step, last, step)
    s5.require_candles(ts, lo, last, step)
    s5.require_candles(ts[:-1], lo, last, step)                    # the bar still forming is not needed
    for bad in (ts[:-2], ts[2:], ts[:0]):
        with pytest.raises(RuntimeError, match="candles incomplete"):
            s5.require_candles(bad, lo, last, step)


def test_results_are_saved_whole_and_never_replaced(tmp_path, monkeypatch):
    out = tmp_path / "study_005"
    with pytest.raises(TypeError):
        s5.save_once(out, {"x": object()})                          # fails while writing
    assert list(out.iterdir()) == []                                # nothing left behind
    s5.save_once(out, {"x": 1})
    with pytest.raises(SystemExit, match="once only"):
        s5.save_once(out, {"x": 2})
    real = s5.Path.exists                                           # another run saves between check and rename
    seen = []
    monkeypatch.setattr(s5.Path, "exists", lambda self, **k: real(self) if seen or seen.append(1) else False)
    with pytest.raises(SystemExit, match="once only"):
        s5.save_once(out, {"x": 3})
    assert [f.name for f in out.iterdir()] == ["results.json"] and '"x": 1' in (out / "results.json").read_text()


def _num(v, places=4):
    return None if v is None or not np.isfinite(v) else round(float(v), places)


@pytest.mark.parametrize("seed", range(12))
def test_matches_the_separately_written_version(seed, monkeypatch):
    """study005_reference.py was written from the protocol's text alone."""
    import study005_reference as ref
    monkeypatch.setattr(s5, "BOOT_N", 2)                            # the bootstrap is exploratory
    monkeypatch.setattr(s5, "day_block_ci", lambda *a, **k: None)
    rng = np.random.default_rng(seed)
    frames, rx = [], {}
    for a in ("A", "B", "C"):
        n = int(rng.integers(500, 900))
        f = _cost_frame(n_days=1, per_day=n, asset=a)
        hi = rng.random(n) < rng.choice([0.2, 0.35, 0.6])
        for c in s5.COST_COLS:
            x = np.round(rng.gamma(2, rng.choice([0.5, 1.0, 1.5]), n) * np.where(hi, rng.choice([1, 1.5, 2]), 1), 1)
            x[rng.random(n) < np.where(hi, rng.choice([0, 0.1, 0.5]), rng.choice([0, 0.02]))] = np.nan
            f[c] = x
        rx[a] = np.where(rng.random(n) < 0.03, np.nan, np.where(hi, rng.choice([1.5, 2.0], n), 1.4999))
        frames.append(f)
    df = pd.concat(frames, ignore_index=True)
    got, want = s5.analyze_frame(df, rx), ref.reference(df, rx)
    for p, h in zip(got["primary"], got["h2_volatility"]):
        w = want[p["asset"]]
        assert p["verdict"] == w["verdict"]
        assert (h["material"], h["decision_relevant"]) == (w["material"], w["decision_relevant"])
        assert (h["n_high_vol"], h["n_normal"]) == (w["n_high_vol"], w["n_normal"])
        for k_got, k_want in (("median_bps", "median"), ("p75_bps", "p75"), ("p90_bps", "p90"), ("adopted_cost_bps", "adopted")):
            assert p[k_got] == _num(w[k_want]), (p["asset"], k_got)
        assert h["ratio"] == _num(w["ratio"])
