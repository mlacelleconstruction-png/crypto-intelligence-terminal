"""MOMENTUM engine: definitions, causality, and the walk-forward cost estimate."""
import numpy as np
import pandas as pd
import pytest

from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.data.synthetic import synthetic_frames
from cit.engines.momentum import (BREAKOUT_N, LOOKBACKS, momentum_features, signal_mask,
                                  walk_forward_mean)
from cit.strategies import momentum_engine

STEP = 300_000


def _panel(n=1500, seed=1, frames=None):
    frames = frames or synthetic_frames(["BTC", "ETH", "SOL"], n, seed=seed)
    last = int(next(iter(frames.values()))["ts"].iloc[-1]) + STEP
    return build_panel(frames, STEP, KIND_SYNTHETIC, "t", now_ms=last), frames


def test_trend_matches_definition():
    p, _ = _panel()
    f = momentum_features(p)
    r = np.diff(np.log(p.close[:, 0]))                      # r[i] = r_{i+1}
    t, L = 900, 12
    sigma = np.std(r[t - 289:t - 1], ddof=1)                # r_{t-288} .. r_{t-1}
    z = (np.log(p.close[t, 0]) - np.log(p.close[t - L, 0])) / (sigma * np.sqrt(L))
    assert f.trend[L][t, 0] == pytest.approx(z, rel=1e-9)
    assert f.accel[L][t, 0] == pytest.approx(z - f.trend[L][t - L, 0], rel=1e-9)


def test_breakout_definition():
    p, _ = _panel()
    f = momentum_features(p)
    N, a = 48, 1
    for t in range(400, 1400, 37):
        prev_hi = p.high[t - N:t, a].max(); prev_lo = p.low[t - N:t, a].min()
        exp = 1.0 if p.close[t, a] > prev_hi else (-1.0 if p.close[t, a] < prev_lo else 0.0)
        assert f.breakout[N][t, a] == exp


def test_all_signals_are_causal():
    """Perturbing every bar after t must not change any signal at bars <= t."""
    p, frames = _panel(seed=4)
    t = 1000
    f0 = momentum_features(p)
    rng = np.random.default_rng(9)
    pert = {}
    for k, df in frames.items():
        d = df.copy()
        fut = d.index[t + 1:]
        for c in ("open", "high", "low", "close"):
            d.loc[fut, c] *= np.exp(rng.normal(0, 0.05, len(fut)))
        d.loc[fut, "high"] = d.loc[fut, ["open", "high", "low", "close"]].max(axis=1)
        d.loc[fut, "low"] = d.loc[fut, ["open", "high", "low", "close"]].min(axis=1)
        d.loc[fut, "quote_volume"] *= 7.0
        pert[k] = d
    p1, _ = _panel(frames=pert)
    f1 = momentum_features(p1)
    arrays = [(f0.trend[L], f1.trend[L]) for L in LOOKBACKS] + [(f0.accel[L], f1.accel[L]) for L in LOOKBACKS] \
        + [(f0.breakout[N], f1.breakout[N]) for N in BREAKOUT_N] + [(f0.vx, f1.vx), (f0.rx, f1.rx)]
    for a0, a1 in arrays:
        np.testing.assert_array_equal(a0[: t + 1], a1[: t + 1])
        assert not np.allclose(np.nan_to_num(a0[t + 50:]), np.nan_to_num(a1[t + 50:]))  # perturbation did bite


def test_signal_mask_signs_and_gates():
    p, _ = _panel()
    f = momentum_features(p)
    cont = signal_mask(f, "trend", 12, 1.5, "none", 1)
    rev = signal_mask(f, "trend", 12, 1.5, "none", -1)
    assert not (cont & rev).any() and cont.any() and rev.any()
    gated = signal_mask(f, "trend", 12, 1.5, "volume", 1)
    assert (gated <= cont).all()
    with pytest.raises(ValueError):
        signal_mask(f, "trend", 12, 1.5, "moon", 1)


def test_walk_forward_mean_only_uses_known_labels():
    t = np.array([0, 1, 2, 10, 11, 20])
    y = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    est = walk_forward_mean(t, y, horizon=5, min_samples=1)
    assert np.isnan(est[0]) and np.isnan(est[2])            # nothing known yet at t=0..2
    assert est[3] == pytest.approx(2.0)                     # at t=10: labels of t=0,1,2 (known at 5,6,7)
    assert est[5] == pytest.approx((1 + 2 + 3 + 4 + 5) / 5)  # t=20: t=10,11 known at 15,16


def test_momentum_strategy_estimate_is_causal():
    p, frames = _panel(n=3000, seed=2)
    cfg = load_config(overrides={"data": {"assets": ["BTC", "ETH", "SOL"]},
                                 "momentum": {"param": 12, "threshold": 1.0, "min_history": 20}})
    bars = np.arange(2000, 2200)
    c0, r0 = momentum_engine(p, bars, cfg)
    cut = {k: v.iloc[:2200] for k, v in frames.items()}       # drop everything after the decision window
    p1, _ = _panel(frames=cut)
    c1, r1 = momentum_engine(p1, bars, cfg)
    a = pd.concat([c0, r0]).sort_values(["t", "asset"]).reset_index(drop=True)
    b = pd.concat([c1, r1]).sort_values(["t", "asset"]).reset_index(drop=True)
    assert len(a) > 10
    np.testing.assert_allclose(a["exp_ret"].astype(float), b["exp_ret"].astype(float))


def test_momentum_config_validation():
    with pytest.raises(ValueError):
        load_config(overrides={"momentum": {"family": "breakout", "param": 12}})
    with pytest.raises(ValueError):
        load_config(overrides={"momentum": {"sign": 0}})


def test_pipeline_runs_momentum_engine_without_memory(tmp_path):
    from cit.pipeline import run_pipeline
    s = run_pipeline(cfg_overrides={"strategy": {"name": "momentum_engine", "hold_bars": 12},
                                    "momentum": {"param": 12, "threshold": 1.0, "min_history": 50}},
                     synthetic=True, runs_dir=tmp_path)
    assert s["kind"] == "SYNTHETIC" and s["memory"]["queries"] == 0
    assert s["splits"]["val"]["start"] - s["splits"]["dev"]["end"] >= 312
    q = s["results"]["val"]["momentum_signal_quality"]
    assert q["signals"] > 0 and q["thinned_excess"]["n"] > 0


# ----------------------------------------------------------------------------- study 008: long lookbacks, rel
LONG = (("trend", 288), ("trend", 2016), ("breakout", 2016), ("rel", 48), ("rel", 288), ("rel", 2016))


def test_long_lookbacks_are_causal_and_defaults_unchanged():
    frames = synthetic_frames(["BTC", "ETH", "SOL", "XRP"], 3500, seed=5)
    p, _ = _panel(frames=frames)
    t = 2900
    f0 = momentum_features(p, extra=LONG)
    base = momentum_features(p)
    for L in LOOKBACKS:                                   # default features identical
        np.testing.assert_array_equal(f0.trend[L], base.trend[L])
        np.testing.assert_array_equal(f0.accel[L], base.accel[L])
    for N in BREAKOUT_N:
        np.testing.assert_array_equal(f0.breakout[N], base.breakout[N])
    assert base.rel == {} and set(base.trend) == set(LOOKBACKS)
    rng = np.random.default_rng(3)
    pert = {}
    for k, df in frames.items():
        d = df.copy()
        fut = d.index[t + 1:]
        for c in ("open", "high", "low", "close"):
            d.loc[fut, c] *= np.exp(rng.normal(0, 0.05, len(fut)))
        d.loc[fut, "high"] = d.loc[fut, ["open", "high", "low", "close"]].max(axis=1)
        d.loc[fut, "low"] = d.loc[fut, ["open", "high", "low", "close"]].min(axis=1)
        pert[k] = d
    p1, _ = _panel(frames=pert)
    f1 = momentum_features(p1, extra=LONG)
    for fam, prm in LONG:
        a, b = f0.signal(fam, prm)[: t + 1], f1.signal(fam, prm)[: t + 1]
        assert np.isfinite(a[-1]).all(), (fam, prm)        # defined by bar t (enough history)
        np.testing.assert_array_equal(a, b, err_msg=f"{fam}({prm}) looks ahead")


def test_rel_matches_definition():
    frames = synthetic_frames(["BTC", "ETH", "SOL", "XRP"], 1200, seed=6)
    p, _ = _panel(frames=frames)
    f = momentum_features(p, extra=(("rel", 48),))
    lc = np.log(p.close)
    t, L = 900, 48
    R = lc[t] - lc[t - L]
    for a in range(4):
        r = np.diff(lc[:, a])
        sigma = np.std(r[t - 289:t - 1], ddof=1)
        assert f.rel[L][t, a] == pytest.approx((R[a] - R.mean()) / (sigma * np.sqrt(L)), rel=1e-9)
    assert abs(np.nansum(f.rel[L][t] * f.sigma[t])) < 1e-9          # relative moves sum to zero


def test_config_accepts_only_registered_long_params():
    ok = load_config(overrides={"momentum": {"family": "rel", "param": 2016, "horizon_bars": 864}})
    assert ok.momentum.family == "rel"
    for bad in ({"family": "rel", "param": 12}, {"family": "accel", "param": 288}, {"family": "trend", "param": 500}):
        with pytest.raises(ValueError):
            load_config(overrides={"momentum": bad})
    with pytest.raises(ValueError):
        momentum_features(_panel()[0], extra=(("rel", 7),))


def test_momentum_engine_runs_a_long_rel_signal_in_the_pipeline(tmp_path):
    from cit.pipeline import run_pipeline, split_embargo
    frames = synthetic_frames(["AAA", "BBB", "CCC", "DDD"], 9000, seed=7)
    p, _ = _panel(frames=frames)
    ov = {"data": {"assets": ["AAA", "BBB", "CCC", "DDD"]}, "baselines": {"random_seeds": 2},
          "strategy": {"name": "momentum_engine", "hold_bars": 288},
          "momentum": {"family": "rel", "param": 288, "threshold": 1.0, "sign": -1, "horizon_bars": 288,
                       "min_history": 20}}
    cfg = load_config(overrides=ov)
    assert split_embargo(cfg) >= 288 + 288
    s = run_pipeline(cfg=cfg, panel=p, runs_dir=tmp_path)
    assert s["results"]["dev"]["metrics"]["total_trades"] >= 0 and "test" not in s["results"]
    default = load_config(overrides={"strategy": {"name": "momentum_engine"}})
    assert split_embargo(default) == max(default.splits.embargo_bars, 288 + 24, 12)   # unchanged


def test_study008_block_statistic_and_selection_never_see_validation():
    from cit import study008 as s8
    t = np.array([0, 10, 300, 310, 900])
    ex = np.array([10.0, 20.0, -5.0, 5.0, 8.0])
    b = s8.block_stats(t, ex, 288)
    assert b["n_blocks"] == 3 and b["mean_bps"] == pytest.approx((15 + 0 + 8) / 3)
    assert len(s8.grid()) == 120
    dev = pd.DataFrame([{"family": "rel", "param": 288, "H": 288, "dev_t": 2.0, "dev_scored": True},
                        {"family": "rel", "param": 48, "H": 96, "dev_t": 2.0, "dev_scored": True},
                        {"family": "trend", "param": 48, "H": 96, "dev_t": 9.0, "dev_scored": False}])
    assert s8.select(dev)["param"] == 48                       # tie -> smaller H; unscored ignored
    with pytest.raises(AssertionError):
        s8.select(dev.assign(val_t=1.0))
    ov = s8.selected_overrides({"family": "rel", "param": 2016, "threshold": 1.0, "sign": 1, "H": 864})
    assert ov["strategy"]["stop_loss_bps"] == 960.0 and ov["strategy"]["take_profit_bps"] == 1440.0
    load_config(overrides={k: v for k, v in ov.items() if k != "data"})      # a valid configuration
