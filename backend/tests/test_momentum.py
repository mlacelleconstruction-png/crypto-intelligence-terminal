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
