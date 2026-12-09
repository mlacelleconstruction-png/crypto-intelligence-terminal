"""Phase 1.5: context features, neighbour matrix, walk-forward calibration."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from cit.calibration import brier, walk_forward_calibrate
from cit.config import MemoryConfig, load_config
from cit.data.synthetic import synthetic_panel
from cit.engines.memory import MemoryEngine
from cit.features import build_features
from cit.pipeline import run_pipeline


def ctx_cfg(**kw):
    base = dict(vol_window=50, rebuild_every_bars=40, min_bank_size=200, feature_set="returns6+context")
    base.update(kw)
    return MemoryConfig(**base)


def test_context_features_shape_and_causality():
    p = synthetic_panel(["BTC", "ETH"], 1500, seed=3)
    cfg = ctx_cfg()
    fs = build_features(p, cfg)
    assert fs.X.shape[1] == 11 and fs.names[-1] == "btc_ret"
    cut = 1000
    p2 = p.slice(0, len(p.ts))
    for arr in ("open", "high", "low", "close", "volume"):
        a = getattr(p, arr).copy()
        a[cut + 1:] *= 1.9
        setattr(p2, arr, a)
    fs2 = build_features(p2, cfg)
    m1, m2 = fs.t <= cut, fs2.t <= cut
    np.testing.assert_array_equal(fs.X[m1], fs2.X[m2])


def test_context_weight_scales_only_context_block():
    p = synthetic_panel(["BTC", "ETH"], 1200, seed=4)
    a = build_features(p, ctx_cfg(context_weight=1.0))
    b = build_features(p, ctx_cfg(context_weight=0.5))
    np.testing.assert_allclose(a.X[:, :6], b.X[:, :6])
    np.testing.assert_allclose(a.X[:, 6:] * 0.5, b.X[:, 6:])


def test_neighbour_matrix_prefix_equals_smaller_k():
    p = synthetic_panel(["A", "B", "C"], 2500, seed=8)
    cfg = MemoryConfig(vol_window=50, rebuild_every_bars=37, min_bank_size=200, k=60)
    fs = build_features(p, cfg)
    q = np.nonzero(fs.t >= 1500)[0][::31]
    df, M = MemoryEngine(fs, cfg).neighbour_matrix(q)
    small = MemoryEngine(fs, dataclasses.replace(cfg, k=20))
    for r in range(0, len(df), 7):
        idx, _ = small.neighbours_bruteforce(int(df["fs_index"].iloc[r]))
        np.testing.assert_array_equal(M[r, :20], idx)


def test_walk_forward_calibration_is_causal_and_improves_overconfidence():
    rng = np.random.default_rng(0)
    n = 30000
    t = np.sort(rng.integers(0, 20000, n))
    true_p = rng.uniform(0.45, 0.55, n)                    # truth is barely informative
    raw_p = 0.5 + (true_p - 0.5) * 4                       # model is 4x overconfident
    y = np.where(rng.random(n) < true_p, 0.001, -0.001)
    mem = pd.DataFrame({"t": t, "p_up": raw_p, "exp_ret": (raw_p - 0.5) * 0.01})
    elig = t + 12
    out = walk_forward_calibrate(mem, y, elig, refit_every=288, min_samples=2000)
    has = out["cal_max_label_eligible"] >= 0
    assert has.sum() > 0.8 * n
    assert (out.loc[has, "cal_max_label_eligible"] <= out.loc[has, "t"]).all()
    assert out.loc[~has, "p_up_cal"].isna().all()           # warm-up rows stay uncalibrated
    assert brier(out["p_up_cal"].to_numpy(), y) < brier(np.where(has, raw_p, np.nan), y)
    assert out.loc[has, "cal_slope"].iloc[-1] < 0.5        # E[r] shrunk strongly


def test_calibration_ignores_future_labels():
    rng = np.random.default_rng(1)
    n = 8000
    t = np.sort(rng.integers(0, 6000, n))
    mem = pd.DataFrame({"t": t, "p_up": rng.random(n), "exp_ret": rng.normal(0, 1e-3, n)})
    y = rng.normal(0, 1e-3, n)
    elig = t + 12
    a = walk_forward_calibrate(mem, y, elig, min_samples=500)
    y2 = y.copy()
    y2[t > 4000] = 1.0                                      # rewrite every later label
    b = walk_forward_calibrate(mem, y2, elig, min_samples=500)
    early = t < 4000 - 300
    np.testing.assert_array_equal(a.loc[early, "p_up_cal"].to_numpy(), b.loc[early, "p_up_cal"].to_numpy())


def test_pipeline_with_context_and_calibration(tmp_path):
    cfg = load_config(overrides={
        "data": {"assets": ["BTC", "ETH", "SOL"]},
        "memory": {"vol_window": 60, "min_bank_size": 500, "feature_set": "returns6+context",
                   "calibration": "walk_forward", "calibration_min_samples": 500, "horizon_bars": 12,
                   "embargo_bars": 12},
        "strategy": {"hold_bars": 12}, "baselines": {"random_seeds": 2}})
    panel = synthetic_panel(["BTC", "ETH", "SOL"], 5000, seed=2)
    s = run_pipeline(cfg=cfg, panel=panel, runs_dir=tmp_path)
    assert s["leakage_audit"]["violations"] == 0
    assert s["splits"]["val"]["start"] - s["splits"]["dev"]["end"] == 18     # embargo >= H + L
    q = s["results"]["val"]["signal_quality"]
    assert "calibration_brier" in q


def test_study_selection_cannot_see_validation_columns():
    from cit.study import select
    df = pd.DataFrame({"H": [6, 12], "k": [20, 40], "dev_n": [300, 500], "dev_t": [1.0, 2.0], "val_t": [5.0, -1.0]})
    with pytest.raises(AssertionError):
        select(df)
    best = select(df.drop(columns=["val_t"]))
    assert best["H"] == 12
    small = pd.DataFrame({"H": [6], "k": [20], "dev_n": [50], "dev_t": [9.0]})
    with pytest.raises(RuntimeError):
        select(small)                                       # n >= 200 rule enforced


def test_invalid_feature_set_rejected():
    with pytest.raises(ValueError):
        load_config(overrides={"memory": {"feature_set": "magic"}})
