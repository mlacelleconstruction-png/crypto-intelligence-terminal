"""Study 014 runner: sigma matches the engine, outcomes by hand, causality, statistics by hand, planted
effect vs useless forecast, range and run guards. Synthetic data only: the study's evaluation range had
not happened yet when this was written (2026-12-13)."""
import json
from datetime import datetime, timezone

import numpy as np
import pytest

from cit import study014 as s14
from cit.backtest.engine import realized_vol_bps
from conftest import make_panel

DAY = 86_400_000


def _ms(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1000)


def _ohlc_from_returns(r, p0=100.0):
    c = p0 * np.exp(np.cumsum(r))
    o = np.r_[p0, c[:-1]]
    return np.column_stack([o, np.maximum(o, c), np.minimum(o, c), c])


def _regime_panel(T, n_assets=2, seed=0, persistent=True):
    """persistent: volatility switches between 5 and 40 bp in 2-day blocks (trailing sigma forecasts it).
    not persistent: each 6-bar window draws its own volatility independently (trailing sigma is useless)."""
    rng = np.random.default_rng(seed)
    ohlc = {}
    for a in range(n_assets):
        if persistent:
            block = rng.choice([5e-4, 40e-4], T // 576 + 1)
            vol = np.repeat(block, 576)[:T]
        else:
            vol = np.repeat(rng.choice([5e-4, 40e-4], T // 6 + 1), 6)[:T]
        ohlc[f"A{a}"] = _ohlc_from_returns(rng.normal(0, 1, T) * vol)
    return make_panel(ohlc)


# -- constants -------------------------------------------------------------------------------------
def test_range_constants_match_protocol():
    assert s14.EVAL_FROM_MS == _ms("2026-12-14")
    assert s14.EVAL_TO_MS == _ms("2027-03-14") and s14.EVAL_TO_MS - s14.EVAL_FROM_MS == 90 * DAY
    assert s14.RUN_NOT_BEFORE_MS == _ms("2027-03-15")
    assert _ms(s14.DATA["start_date"]) == s14.EVAL_FROM_MS - 2 * DAY and 2 * 288 > s14.LOOKBACK
    assert _ms(s14.DATA["end_date"]) == s14.EVAL_TO_MS + DAY and 288 > max(s14.SECONDARY_H)
    assert (s14.BASE_FRAC, s14.TARGET_BPS, s14.LOOKBACK, s14.MIN_MULT, s14.MAX_MULT, s14.MIN_VALID) == \
        (0.10, 15.0, 288, 0.5, 2.0, 0.8)
    assert s14.PRIMARY_H == 6 and s14.SECONDARY_H == (12, 48)
    assert s14.ECON == {"V1": 0.15, "V2": 0.05} and s14.MAX_EXCLUDED == 0.05 and s14.SEED == 14
    assert s14.RV_FLOOR_Q == 0.01


# -- inputs ----------------------------------------------------------------------------------------
def test_sigma_matches_engine_including_gaps():
    T = 900
    rng = np.random.default_rng(3)
    o = _ohlc_from_returns(rng.normal(0, 12e-4, T))
    o[400:420] = np.nan                  # 20 missing bars: window still >= 80 % valid
    o[600:700] = np.nan                  # 100 missing bars: under 80 % valid for a while
    p = make_panel({"A": o})
    sig = s14.sigma_bps(p)
    for t in [0, 287, 288, 289, 410, 450, 650, 700, 760, 899]:
        ref = realized_vol_bps(p, t, 0, 288, 0.8)
        if ref is None:
            assert np.isnan(sig[t, 0]), t
        else:
            assert sig[t, 0] == pytest.approx(ref, rel=1e-9), t
    flat = make_panel({"A": np.tile([100.0] * 4, (400, 1))})
    assert np.isnan(s14.sigma_bps(flat)[350, 0])                    # sigma 0 -> no size, as in the engine


def test_multiplier_clips():
    m = s14.multiplier(np.array([3.0, 7.5, 15.0, 30.0, 60.0, np.nan]))
    np.testing.assert_allclose(m[:5], [2.0, 2.0, 1.0, 0.5, 0.5])
    assert np.isnan(m[5])


# -- outcomes --------------------------------------------------------------------------------------
def test_outcomes_by_hand():
    c = np.array([100.0, 101.0, 99.0, 102.0, 102.0, 103.0])
    o = np.r_[100.0, 100.5, 101.0, 99.5, 102.0, 102.0]
    arr = np.column_stack([o, np.maximum(o, c), np.minimum(o, c), c])
    out = s14.outcomes(make_panel({"A": arr}), 3)
    r = np.diff(np.log(c))
    assert out["RV"][0, 0] == pytest.approx(np.sqrt((r[0:3] ** 2).sum()) * 1e4)    # r_1..r_3
    assert out["RET"][0, 0] == pytest.approx((c[3] - o[1]) / o[1] * 1e4)
    assert np.isfinite(out["RV"][2, 0]) and np.isnan(out["RV"][3, 0])               # needs t+H in the data
    gap = arr.copy(); gap[4] = np.nan
    g = s14.outcomes(make_panel({"A": gap}), 3)
    assert np.isnan(g["RV"][1:4, 0]).all() and np.isfinite(g["RV"][0, 0])


def test_causality_inputs_use_bars_up_to_t_and_outcomes_end_at_t_plus_H():
    T, t, H = 1200, 900, 6
    rng = np.random.default_rng(5)
    base = _ohlc_from_returns(rng.normal(0, 15e-4, T))
    p0 = make_panel({"A": base})
    fut = base.copy(); fut[t + 1:] *= 1.3; fut[t + 1:, 1] *= 1.1
    np.testing.assert_array_equal(s14.sigma_bps(p0)[: t + 1], s14.sigma_bps(make_panel({"A": fut}))[: t + 1])
    far = base.copy(); far[t + H + 1:] *= 0.7                       # after the holding window
    o0, o1 = s14.outcomes(p0, H), s14.outcomes(make_panel({"A": far}), H)
    for k in o0:
        assert o0[k][t, 0] == pytest.approx(o1[k][t, 0])


# -- statistics ------------------------------------------------------------------------------------
def test_stats_by_hand():
    lnRf = np.array([0.0, 1.0, 2.0, 3.0])
    m = np.array([2.0, 1.0, 1.0, 0.5])
    lnRv = lnRf + np.log(m)
    ret = np.array([-10.0, 5.0, -20.0, 1.0])
    s = s14.Sample(lnRf, lnRv, m, ret, np.array([0, 0, 1, 1]), np.arange(4), 2)
    st = s.stats(np.ones(4))
    assert st["rho_pool"] == pytest.approx(1 - np.var(lnRv) / np.var(lnRf))
    wf = np.var(np.r_[lnRf[:2] - 0.5, lnRf[2:] - 2.5]); wv = np.var(np.r_[lnRv[:2] - lnRv[:2].mean(), lnRv[2:] - lnRv[2:].mean()])
    assert st["rho_within"] == pytest.approx(1 - wv / wf)
    assert st["k"] == pytest.approx(1 / m.mean())
    assert st["q99_loss_fixed"] == pytest.approx(2.0)               # largest fixed loss: 0.10 * 20 bp
    assert st["q99_loss_vol"] == pytest.approx(0.10 * 20 * 1.0 * st["k"])
    assert st["var_ratio"] == pytest.approx(((st["k"] * m * ret) ** 2).sum() / (ret ** 2).sum())
    w = np.array([2.0, 0, 1, 1])                                    # bootstrap weights act as repeats
    rep = s14.Sample(np.r_[lnRf[0], lnRf], np.r_[lnRv[0], lnRv], np.r_[m[0], m], np.r_[ret[0], ret],
                     np.array([0, 0, 0, 1, 1]), np.arange(5), 2)
    keep = np.array([True, True, False, True, True])
    sub = s14.Sample(rep.lnRf[keep], rep.lnRv[keep], rep.m[keep], rep.ret[keep], rep.asset[keep], np.arange(4), 2)
    a, b = s.stats(w), sub.stats(np.ones(4))
    for key in ("rho_pool", "rho_within", "k", "Q", "var_ratio"):
        assert a[key] == pytest.approx(b[key])


def test_expected_shortfall_fractional_cut():
    xs = np.arange(1.0, 101.0)                                       # 100 equal weights
    assert s14._wes_upper_sorted(xs, np.ones(100), 0.975) == pytest.approx((100 + 99 + 0.5 * 98) / 2.5)


# -- planted effect vs useless forecast ------------------------------------------------------------
def test_planted_persistent_volatility_is_detected():
    p = _regime_panel(288 * 24, seed=1, persistent=True)
    lo, hi = 288 * 2, 288 * 23
    r = s14.analyze_horizon(p, lo, hi, 6, s14.sigma_bps(p), reps=200)
    assert r["V1"]["rho_pool"] > 0.15 and r["V2"]["rho_within"] > 0.05
    assert r["V1"]["pass"] and r["V2"]["pass"] and not r["T"]["fails"] and r["pass"]
    assert r["placebo"]["rho_within"] < r["V2"]["rho_within"]
    assert all(row["forecast_slope"] > 0.5 for row in r["per_asset"])
    vr = r["exposure_matched_pnl_variance_ratio"]                   # vol-matched sizing lowers P&L variance here
    assert vr["ratio"] < 1 and vr["ci95"][1] < 1 and "Never decides" in vr["label"]
    fl = r["floored_rv_robustness"]
    assert fl["rho_within"] > 0.05 and fl["rho_within_p"] < 0.05 and fl["rho_pool"] > 0.15


def test_floor_raises_only_the_lowest_rv_and_is_arm_neutral():
    rng = np.random.default_rng(11)
    n = 1000
    lnRf = rng.normal(0, 1, n); m = rng.uniform(0.5, 2.0, n)
    s = s14.Sample(lnRf, lnRf + np.log(m), m, rng.normal(0, 10, n), np.repeat([0, 1], n // 2), np.arange(n), 2)
    f = s14.floored(s)
    for a in (0, 1):
        i = s.asset == a
        q = np.quantile(lnRf[i], 0.01)
        np.testing.assert_allclose(f.lnRf[i], np.maximum(lnRf[i], q))
    np.testing.assert_allclose(f.lnRv - f.lnRf, np.log(m))          # same floor in both arms
    assert int((f.lnRf != lnRf).sum()) <= 2 * (n // 2 // 100 + 1)


def test_useless_forecast_does_not_pass():
    p = _regime_panel(288 * 24, seed=2, persistent=False)
    lo, hi = 288 * 2, 288 * 23
    r = s14.analyze_horizon(p, lo, hi, 6, s14.sigma_bps(p), reps=200)
    assert r["V2"]["rho_within"] < 0.02 and not r["V2"]["pass"] and not r["pass"]


# -- range and run guards --------------------------------------------------------------------------
def test_no_entry_before_range_and_data_limited_label():
    p = _regime_panel(288 * 6, n_assets=1, seed=4)
    lo, hi = 288 * 2, 288 * 5
    s, counts = s14.entries(p, lo, hi, 6, s14.sigma_bps(p))
    assert counts["entries"] == (hi - lo) // 6 and s.day.min() >= p.ts[lo] // DAY
    o = _ohlc_from_returns(np.random.default_rng(9).normal(0, 1e-3, 288 * 6))
    o[288 * 3: 288 * 3 + 120] = np.nan                               # a 10-hour gap inside the range
    r = s14.analyze_horizon(make_panel({"A": o}), lo, hi, 6, s14.sigma_bps(make_panel({"A": o})), reps=50)
    assert r["counts"]["excluded_share"] > 0.05 and r["data_limited"] and not r["pass"]


def test_run_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(s14, "OUT", tmp_path / "study_014")
    monkeypatch.setattr(s14, "STUDY013_SUMMARY", tmp_path / "study_013" / "summary.json")
    with pytest.raises(SystemExit, match="before 2027-03-15"):
        s14.run(now_ms=s14.RUN_NOT_BEFORE_MS - 1)
    with pytest.raises(SystemExit, match="after study 013"):
        s14.run(now_ms=s14.RUN_NOT_BEFORE_MS)
    (tmp_path / "study_013").mkdir()
    (tmp_path / "study_013" / "summary.json").write_text("{}")
    (tmp_path / "study_014").mkdir()
    (tmp_path / "study_014" / "summary.json").write_text(json.dumps({"study": "014"}))
    with pytest.raises(SystemExit, match="once only"):
        s14.run(now_ms=s14.RUN_NOT_BEFORE_MS)


def test_replay_runs_both_sizings():
    p = _regime_panel(288 * 5, n_assets=2, seed=6)
    out = s14.replay(p, {}, 288 * 2, 288 * 4, seeds=2, n_cand=60)
    assert set(out["median_by_sizing"]) == {"fixed", "vol_target"}
    assert len(out["per_seed"]) == 4 and "no inference" in out["label"]
    assert all(r["trades"] > 0 for r in out["per_seed"])
    assert out["config"]["fixed"]["execution"]["sizing"] == "fixed"
    assert out["config"]["vol_target"]["execution"]["sizing"] == "vol_target"
    assert out["config_hash"]["fixed"] != out["config_hash"]["vol_target"]
    assert set(out["active_settings"]) == {"cost_model", "toxicity_veto"}
    json.dumps(out, default=float)                                  # the summary stays serialisable
