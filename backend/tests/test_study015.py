"""Study 015 runner and funding fetcher: constants, causality, planted effects, degeneracy, cost
accounting, GUARDIAN path, run-once guard. Synthetic data only: written before any 2020-2024 data
or funding history was downloaded."""
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from cit import funding as fu
from cit import study015 as s15
from cit.live import feeds
from conftest import make_panel

ASSETS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"]
MON = 1_641_168_000_000                     # Monday 2022-01-03 00:00 UTC
WEEK_MS, DAY_MS = s15.WEEK_MS, s15.DAY_MS


def _ms(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1000)


def synth(n_weeks=30, seed=0, trend_effect=0.0, funding_effect=0.0, const_funding=False, noise=0.03):
    """8 assets on a 5m grid from 60 days before MON. Weekly log returns = noise + optional planted
    effects that are causal by construction:
      * trend: a per-asset regime sign that persists 16 weeks, times `trend_effect`;
      * funding: -funding_effect x (funding level of the 7 days BEFORE the week) / 1e-4."""
    rng = np.random.default_rng(seed)
    A, pre_days = len(ASSETS), 60
    start = MON - pre_days * DAY_MS
    n_bars = (pre_days + 7 * n_weeks + 3) * 288
    ts = start + 300_000 * np.arange(n_bars, dtype="int64")
    wk = (ts - MON) // WEEK_MS                          # week index of every bar (negative before MON)
    w_lo, w_hi = int(wk.min()), int(wk.max())
    js = np.arange(-60, n_weeks + 2)                   # funding blocks ending at MON + j weeks
    g = rng.normal(0, 1e-4, (len(js), A))
    if const_funding:
        g = np.tile(np.arange(A) * 1e-5, (len(js), 1))
    phase = rng.integers(0, 16, A)
    weeks = np.arange(w_lo, w_hi + 1)
    r = rng.normal(0, noise, (len(weeks), A))
    regime = np.where(((weeks[:, None] + phase[None, :]) // 16) % 2 == 0, 1.0, -1.0)
    r += trend_effect * regime
    gi = {int(j): i for i, j in enumerate(js)}
    for i, w in enumerate(weeks):
        if int(w) in gi:
            r[i] -= funding_effect * g[gi[int(w)]] / 1e-4
    per_bar = r[wk - w_lo] / 2016 + rng.normal(0, 1e-4, (n_bars, A))
    logp = np.log(100.0) + np.cumsum(per_bar, axis=0)
    c = np.exp(logp)
    o = np.vstack([c[:1], c[:-1]])
    ohlc = {a: np.column_stack([o[:, j], np.maximum(o[:, j], c[:, j]) * 1.00001,
                                np.minimum(o[:, j], c[:, j]) * 0.99999, c[:, j]]) for j, a in enumerate(ASSETS)}
    panel = make_panel(ohlc, start=start)
    funding = {}
    for j, a in enumerate(ASSETS):
        times, rates = [], []
        for k, jj in enumerate(js):
            m_end = MON + int(jj) * WEEK_MS
            t8 = m_end - 7 * DAY_MS + 8 * 3_600_000 * np.arange(21)
            times.append(t8)
            rates.append(g[k, j] + (np.zeros(21) if const_funding else rng.normal(0, 1e-6, 21)))
        funding[a] = (np.concatenate(times).astype("int64"), np.concatenate(rates))
    return panel, funding


# ------------------------------------------------------------------ constants and fetcher
def test_constants_match_protocol():
    assert s15.FIRST_MS == _ms("2021-01-04") and pd.Timestamp(s15.FIRST_MS, unit="ms").day_name() == "Monday"
    last = s15.FIRST_MS + (s15.N_WEEKS - 1) * WEEK_MS
    assert last == _ms("2024-09-09") and last + WEEK_MS == _ms("2024-09-16") < _ms(s15.SPOT["end_date"])
    assert s15.SPOT == {"dataset": "history_2020", "start_date": "2020-09-20", "end_date": "2024-09-20"}
    assert _ms("2020-09-20") <= s15.FIRST_MS - s15.L_H3 * DAY_MS                     # spot warm-up covers 56 days
    assert _ms("2019-12-01") <= s15.FIRST_MS - (s15.PCT_PREV + 1) * WEEK_MS         # funding warm-up: 52 weeks + 7 d
    assert (s15.L_H3, s15.L_H4, s15.PAIR, s15.CROWD_Q, s15.PCT_PREV) == (56, 28, 2, 0.80, 52)
    assert (s15.NW_LAGS, s15.SEED, s15.N_RANDOM) == (4, 15, 1000)


def test_funding_path_allowlisted_and_order_paths_still_refused():
    feeds._check("https://fapi.binance.com/fapi/v1/fundingRate", {"symbol": "BTCUSDT"})
    for url in ("https://fapi.binance.com/fapi/v1/order", "https://fapi.binance.com/fapi/v2/account",
                "https://fapi.binance.com/fapi/v1/listenKey"):
        with pytest.raises(feeds.FeedError):
            feeds._check(url, None)


def test_fetch_funding_paginates_and_keeps_window():
    t0 = _ms("2020-01-01")
    allp = [{"fundingTime": t0 + 8 * 3_600_000 * i + 3, "fundingRate": str(1e-4 + i * 1e-8)} for i in range(2500)]
    calls = []

    def get(url, params, timeout):
        calls.append(params)
        assert url == fu.URL and set(params) == {"symbol", "startTime", "endTime", "limit"}
        rows = [r for r in allp if params["startTime"] <= r["fundingTime"] <= params["endTime"]]
        return rows[:params["limit"]]

    end = t0 + 8 * 3_600_000 * 2200
    df = fu.fetch_funding("BTCUSDT", t0, end, get=get, pause_s=0)
    assert len(df) == 2200 and df["funding_time"].is_monotonic_increasing
    assert df["funding_time"].max() < end and len(calls) == 3


def test_fetch_dataset_once_and_load(tmp_path):
    t0 = _ms("2020-01-01")

    def get(url, params, timeout):
        return [{"fundingTime": t, "fundingRate": "0.0001"} for t in range(params["startTime"], params["endTime"] + 1,
                                                                         8 * 3_600_000)][:params["limit"]]

    man = fu.fetch_dataset("t", "2020-01-01", "2020-01-11", ["BTC", "ETH"], base=tmp_path, get=get, log=lambda m: None)
    assert man["assets"]["BTC"]["rows"] == 30 and man["assets"]["BTC"]["first_ts"] == t0
    times, rates = fu.load_funding("t", ["BTC", "ETH"], base=tmp_path)["ETH"]
    assert len(times) == 30 and np.allclose(rates, 1e-4)
    with pytest.raises(SystemExit):
        fu.fetch_dataset("t", "2020-01-01", "2020-01-11", ["BTC"], base=tmp_path, get=get, log=lambda m: None)


# ------------------------------------------------------------------ signals
def test_f7_window_is_strictly_before_the_decision():
    times = np.array([MON - 7 * DAY_MS - 1, MON - 7 * DAY_MS, MON - 1, MON], dtype="int64")
    rates = np.array([1.0, 2.0, 4.0, 8.0])
    f = s15.f7_at({"BTC": (times, rates)}, ["BTC"], np.array([MON]))
    assert f[0, 0] == 6.0                      # [MON - 7 d, MON): the prints at MON - 7 d and MON - 1 only
    late = s15.f7_at({"BTC": (times[2:], rates[2:])}, ["BTC"], np.array([MON]))
    assert np.isnan(late[0, 0])                # first print after MON - 7 d: no complete window


def test_causality_signals_ignore_the_future():
    panel, funding = synth(n_weeks=20, seed=1)
    dec = s15.decision_bars(panel.ts, MON, 20)
    w = 10
    t56, t28 = s15.trend(panel, dec, 56), s15.trend(panel, dec, 28)
    f7 = s15.f7_at(funding, ASSETS, MON + WEEK_MS * np.arange(20))
    cut = int(dec[w]) + 1
    rng = np.random.default_rng(9)
    noisy = {k: getattr(panel, k).copy() for k in ("open", "high", "low", "close")}
    for k in noisy:
        noisy[k][cut:] *= np.exp(rng.normal(0, 0.2, noisy[k][cut:].shape))
    p2 = replace(panel, **noisy)
    f2 = {a: (t, np.where(t >= MON + w * WEEK_MS, r * -50, r)) for a, (t, r) in funding.items()}
    assert np.array_equal(s15.trend(p2, dec, 56)[:w + 1], t56[:w + 1], equal_nan=True)
    assert np.array_equal(s15.trend(p2, dec, 28)[:w + 1], t28[:w + 1], equal_nan=True)
    assert np.array_equal(s15.f7_at(f2, ASSETS, MON + WEEK_MS * np.arange(20))[:w + 1], f7[:w + 1], equal_nan=True)
    _, fb, pct = s15.crowding(funding, ASSETS, MON, 20)
    _, fb2, pct2 = s15.crowding(f2, ASSETS, MON, 20)
    assert np.array_equal(pct[:w + 1], pct2[:w + 1], equal_nan=True)
    assert [s15.pick(f7[i], 2, True) for i in range(w + 1)] == \
           [s15.pick(s15.f7_at(f2, ASSETS, MON + WEEK_MS * np.arange(20))[i], 2, True) for i in range(w + 1)]


def test_missing_prices_follow_the_protocol_rules():
    x = np.array([[1.0], [np.nan], [np.nan], [4.0], [np.nan]])
    assert s15.last_valid(x, 2, 12)[0] == 1.0 and np.isnan(s15.last_valid(x, 2, 0)[0])
    assert s15.first_valid(x, 1, 288)[0] == 4.0 and np.isnan(s15.first_valid(x, 4, 288)[0])
    assert s15.pick(np.array([3.0, 1.0, 1.0, np.nan]), 2, lowest=True) == [1, 2]      # ties: earlier asset
    assert s15.pick(np.array([3.0, 5.0, 5.0, np.nan]), 2, lowest=False) == [1, 2]


# ------------------------------------------------------------------ statistics and costs
def test_cost_accounting_by_hand():
    side = 13e-4
    W = np.tile([0.5, 0.5], (4, 1))
    flat = s15.simulate(W, np.zeros((4, 2)), side)
    assert np.log1p(flat["r_net"]).sum() == pytest.approx(2 * np.log(1 - side))      # one entry, one exit
    y = np.zeros((2, 2)); y[0, 0] = np.log(2.0)
    d = s15.simulate(np.tile([0.5, 0.5], (2, 1)), y, side)
    assert d["turnover"][1] == pytest.approx(1 / 3)                                    # drift 2/3, 1/3 -> back to 1/2
    assert d["r_gross"][0] == pytest.approx(0.5)


def test_newey_west_matches_ols_without_autocorrelation_terms():
    rng = np.random.default_rng(0)
    x = rng.normal(0.3, 1, 400)
    b, se = s15.nw_ols(x, np.ones((400, 1)), lags=0)
    assert b[0] == pytest.approx(x.mean()) and se[0] == pytest.approx(x.std(ddof=0) / np.sqrt(400) * np.sqrt(400 / 399))


# ------------------------------------------------------------------ evaluation end to end
def test_planted_trend_and_funding_effects_are_found():
    panel, funding = synth(n_weeks=60, seed=2, trend_effect=0.03, funding_effect=0.02, noise=0.02)
    r = s15.evaluate(panel, funding, first_ms=MON, n_weeks=60, n_random=40, guardian=False)["summary"]["hypotheses"]
    assert r["H3"]["t"] > 3 and r["H3"]["S"]
    assert r["H1"]["t"] > 3 and r["H1"]["S"]
    for h in s15.HYP:
        assert r[h]["verdict"] in ("PASS", "FAIL", "DEGENERATE")


def test_no_effect_is_not_found_and_random_baseline_is_reproducible():
    panel, funding = synth(n_weeks=40, seed=3)
    a = s15.evaluate(panel, funding, first_ms=MON, n_weeks=40, n_random=30, guardian=False)["summary"]["hypotheses"]
    b = s15.evaluate(panel, funding, first_ms=MON, n_weeks=40, n_random=30, guardian=False)["summary"]["hypotheses"]
    assert all(a[h]["E4_random_p95"] == b[h]["E4_random_p95"] for h in s15.HYP)
    assert sum(a[h]["S"] for h in s15.HYP) <= 1


def test_static_funding_ranking_is_degenerate_and_left_out_of_holm():
    panel, funding = synth(n_weeks=30, seed=4, const_funding=True)
    r = s15.evaluate(panel, funding, first_ms=MON, n_weeks=30, n_random=10, guardian=False)["summary"]["hypotheses"]
    assert r["H1"]["pair_change_share"] == 0.0 and r["H1"]["degenerate"] and r["H1"]["verdict"] == "DEGENERATE"
    assert r["H1"]["holm_significant"] is False
    assert r["H2"]["degenerate"]                     # constant basket funding is never "crowded"


def test_guardian_backtest_goes_through_guardian(cfg):
    panel, funding = synth(n_weeks=12, seed=5, trend_effect=0.02)
    out = s15.evaluate(panel, funding, first_ms=MON, n_weeks=12, n_random=5, cfg=cfg)["summary"]["guardian_backtest"]
    assert out["settings"]["max_positions"] == cfg.execution.max_positions == 4
    for h in s15.HYP:
        g = out[h]
        assert g["accepted"] <= g["candidates"] and g["trades"] <= g["accepted"]
    assert out["H2"]["rejections"].get("max_positions", 0) > 0      # 8 basket candidates, 4 slots
    assert out["H1"]["trades"] > 0


def test_run_refuses_a_second_run(tmp_path, monkeypatch):
    (tmp_path / "summary.json").write_text("{}")
    monkeypatch.setattr(s15, "OUT", tmp_path)
    with pytest.raises(SystemExit, match="once only"):
        s15.run()
