import numpy as np

from cit.config import MemoryConfig
from cit.data.synthetic import synthetic_panel
from cit.features import asset_features, build_features


def test_feature_vector_and_label_match_definition():
    cfg = MemoryConfig(vol_window=20, normalization="trailing_vol")
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200)))
    X, y = asset_features(close, cfg)
    t = 100
    r = np.diff(np.log(close))                  # r[i-1] = ln(C_i / C_{i-1})
    rets = r[t - 6:t]                           # r_{t-5} .. r_t
    scale = np.std(r[t - 1 - 20:t - 1], ddof=1)  # r_{t-20} .. r_{t-1}
    np.testing.assert_allclose(X[t], rets / scale, rtol=1e-10)
    assert np.isclose(y[t], np.log(close[t + 6] / close[t]))
    assert np.isnan(y[-1]) and np.isnan(y[-6]) and np.isfinite(y[-7])


def test_no_normalization_uses_raw_returns():
    cfg = MemoryConfig(normalization="none")
    close = np.array([100, 101, 102, 101, 100, 99, 100, 101.0])
    X, _ = asset_features(close, cfg)
    np.testing.assert_allclose(X[6], np.diff(np.log(close))[0:6])


def test_features_are_causal_under_future_perturbation():
    cfg = MemoryConfig(vol_window=50)
    rng = np.random.default_rng(2)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    X1, _ = asset_features(close, cfg)
    c2 = close.copy()
    c2[251:] *= np.exp(rng.normal(0, 0.05, len(c2) - 251))   # rewrite the future after bar 250
    X2, _ = asset_features(c2, cfg)
    np.testing.assert_array_equal(X1[:251], X2[:251])


def test_label_ready_is_t_plus_horizon():
    p = synthetic_panel(["A", "B"], 600, seed=3)
    fs = build_features(p, MemoryConfig(vol_window=50))
    assert (fs.label_ready == fs.t + 6).all()
    assert np.all(np.diff(fs.t) >= 0)          # chronological ordering
