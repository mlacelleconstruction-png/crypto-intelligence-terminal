"""Study 009 (ORDER FLOW, toxicity): definitions, causality, the clustered regression, selection."""
import numpy as np
import pandas as pd
import pytest

from cit import study009 as s9
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.engines import orderflow as of

STEP = 300_000
START = 1_700_000_100_000 // STEP * STEP


def _frames(T, seed=0, assets=("A", "B")):
    rng = np.random.default_rng(seed)
    out = {}
    for a in assets:
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, T)))
        qv = rng.uniform(1e5, 2e5, T)
        out[a] = pd.DataFrame({"ts": START + STEP * np.arange(T, dtype="int64"), "open": c, "high": c * 1.001,
                               "low": c * 0.999, "close": c, "volume": qv / c, "quote_volume": qv, "trades": 1.0,
                               "taker_buy_base": np.nan, "taker_buy_quote": qv * rng.uniform(0.2, 0.8, T)})
    return out


def _panel(frames):
    T = len(next(iter(frames.values())))
    return build_panel(frames, STEP, KIND_SYNTHETIC, "test", now_ms=START + STEP * (T + 1))


def test_toxicity_definition_by_hand():
    p = _panel(_frames(100))
    b, v = p.taker_buy_quote[:, 1], p.quote_volume[:, 1]
    tox = of.toxicity(p, 12)[:, 1]
    assert np.isnan(tox[10])
    t = 60
    assert tox[t] == pytest.approx(np.abs(2 * b[t - 11:t + 1] - v[t - 11:t + 1]).sum() / v[t - 11:t + 1].sum(), rel=1e-12)
    assert np.nanmin(of.toxicity(p, 48)) >= 0 and np.nanmax(of.toxicity(p, 48)) <= 1


def test_toxicity_and_percentile_are_causal():
    fr = _frames(700, seed=3)
    p0 = _panel(fr)
    t = 600
    pert = {}
    rng = np.random.default_rng(5)
    for k, d in fr.items():
        d = d.copy()
        d.loc[t + 1:, "taker_buy_quote"] = d.loc[t + 1:, "quote_volume"] * rng.uniform(0, 1, len(d) - t - 1)
        d.loc[t + 1:, "quote_volume"] *= 9.0
        d.loc[t + 1:, ["open", "high", "low", "close"]] *= 1.3
        pert[k] = d
    p1 = _panel(pert)
    for n in (12, 48):
        a0, a1 = of.toxicity(p0, n), of.toxicity(p1, n)
        np.testing.assert_array_equal(a0[: t + 1], a1[: t + 1])
        q0, q1 = of.toxicity_pct(a0, 200), of.toxicity_pct(a1, 200)
        assert np.isfinite(q0[t]).all()
        np.testing.assert_array_equal(q0[: t + 1], q1[: t + 1])


def test_forward_vol_ratio_definition():
    rng = np.random.default_rng(2)
    r = rng.normal(0, 0.01, (50, 2)); r[0] = np.nan
    sigma = np.full((50, 2), 0.01)
    y = s9.forward_log_vol_ratio(r, sigma, 5)
    t = 20
    assert y[t, 0] == pytest.approx(np.log(np.sqrt(np.mean(r[t + 1:t + 6, 0] ** 2)) / 0.01))
    assert np.isnan(y[-5:]).all()                       # outcome beyond the data is unknown
    r[23, 1] = np.nan
    assert np.isnan(s9.forward_log_vol_ratio(r, sigma, 5)[20, 1])


def test_clustered_ols_recovers_a_planted_effect_and_not_a_missing_one():
    rng = np.random.default_rng(0)
    N, G = 4000, 200
    g = rng.integers(0, G, N)
    shock = rng.normal(0, 0.3, G)[g]                     # common daily shock: clustering matters
    x = rng.normal(size=N)
    D = (rng.uniform(size=N) < 0.1).astype(float)
    X = np.column_stack([np.ones(N), x, D])
    for c_true, expect_sig in ((0.2, True), (0.0, False)):
        y = 0.5 + 0.8 * x + c_true * D + shock + rng.normal(0, 0.3, N)
        b, se = s9.clustered_ols(y, X, g)
        assert b[2] == pytest.approx(c_true, abs=0.06)
        assert (abs(b[2] / se[2]) > 3) == expect_sig
    # with a shared shock, clustered SEs on the intercept exceed the naive ones
    naive = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * np.var(y - X @ b, ddof=3))
    assert se[0] > 2 * naive[0]


def test_grid_and_selection_never_see_validation():
    assert len(s9.grid()) == 27
    dev = pd.DataFrame([{"n": 48, "q": 0.9, "H": 48, "dev_t": 3.0}, {"n": 12, "q": 0.9, "H": 12, "dev_t": 3.0},
                        {"n": 288, "q": 0.8, "H": 288, "dev_t": 1.0}])
    assert s9.select(dev)["H"] == 12
    with pytest.raises(AssertionError):
        s9.select(dev.assign(val_t=0.0))
