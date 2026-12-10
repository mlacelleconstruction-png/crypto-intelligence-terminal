"""Study 007 (ORDER FLOW, taker flow): definitions, causality, panel plumbing, selection rule."""
import numpy as np
import pandas as pd
import pytest

from cit import study007 as s7
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.engines import orderflow as of

STEP = 300_000
START = 1_700_000_100_000 // STEP * STEP


def _panel(T=900, seed=0, assets=("A", "B")):
    rng = np.random.default_rng(seed)
    frames = {}
    for a in assets:
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, T)))
        qv = rng.uniform(1e5, 2e5, T)
        frames[a] = pd.DataFrame({"ts": START + STEP * np.arange(T, dtype="int64"), "open": c, "high": c * 1.001,
                                  "low": c * 0.999, "close": c, "volume": qv / c, "quote_volume": qv, "trades": 1.0,
                                  "taker_buy_base": np.nan, "taker_buy_quote": qv * rng.uniform(0.2, 0.8, T)})
    return build_panel(frames, STEP, KIND_SYNTHETIC, "test", now_ms=START + STEP * (T + 1))


def test_taker_flow_definition_by_hand():
    p = _panel(50)
    b, q = p.taker_buy_quote[:, 0], p.quote_volume[:, 0]
    tf6 = of.taker_flow(p, 6)[:, 0]
    assert np.isnan(tf6[4])
    assert tf6[10] == pytest.approx(2 * b[5:11].sum() / q[5:11].sum() - 1)
    assert of.taker_flow(p, 1)[3, 0] == pytest.approx(2 * b[3] / q[3] - 1)


def test_z_uses_only_the_previous_24h():
    p = _panel(700)
    tf = of.taker_flow(p, 6)[:, 1]
    z = of.flow_z(p, 6)[:, 1]
    t = 650
    prior = tf[t - 288:t]
    assert z[t] == pytest.approx((tf[t] - prior.mean()) / prior.std(ddof=1))
    assert np.isnan(of.flow_z(p, 6)[290, 1])                  # tf needs 6 bars, then 288 prior values


def test_features_are_causal_under_future_perturbation():
    p = _panel(900)
    z0 = of.flow_features(p)
    cut = 700
    p.taker_buy_quote[cut + 1:] = p.quote_volume[cut + 1:] * 0.99   # rewrite the future
    p.quote_volume[cut + 1:] *= 3
    z1 = of.flow_features(p)
    for L in of.LOOKBACKS:
        np.testing.assert_array_equal(z0[L][:cut + 1], z1[L][:cut + 1])


def test_mask_signs():
    z = np.array([[-3.0, 0.0, 3.0, np.nan]])
    assert of.flow_mask(z, 2.5, 1).tolist() == [[False, False, True, False]]
    assert of.flow_mask(z, 2.5, -1).tolist() == [[True, False, False, False]]


def test_panel_slice_keeps_taker_and_fingerprint_ignores_it():
    p = _panel(100)
    s = p.slice(10, 20)
    np.testing.assert_array_equal(s.taker_buy_quote, p.taker_buy_quote[10:20])
    fp = p.fingerprint()
    p.taker_buy_quote = None
    assert p.fingerprint() == fp


def test_selection_is_blind_to_validation_and_prefers_short_horizon():
    dev = pd.DataFrame([{"L": 1, "threshold": 2.0, "sign": 1, "H": 12, "dev_n": 400, "dev_t": 2.0},
                        {"L": 6, "threshold": 2.0, "sign": 1, "H": 6, "dev_n": 400, "dev_t": 2.0},
                        {"L": 6, "threshold": 2.5, "sign": 1, "H": 6, "dev_n": 50, "dev_t": 8.0}])
    assert s7.select(dev)["H"] == 6
    with pytest.raises(AssertionError):
        s7.select(dev.assign(val_t=1.0))


def test_labels_end_inside_the_range(monkeypatch):
    p = _panel(900)
    ev = s7.Evaluator.__new__(s7.Evaluator)
    ev.panel = p
    ev.z = {1: np.full(p.close.shape, 9.0)}                  # signal on every bar
    H = 12
    lc = np.log(p.close)
    F = np.full(lc.shape, np.nan); F[:-H] = lc[H:] - lc[:-H]
    ev.fwd, ev.mkt = {H: F}, {H: np.zeros(len(p.ts))}
    a, ex, raw = ev.events({"L": 1, "threshold": 1.0, "sign": 1, "H": H}, [(600, 700)])
    # one signal per asset per H, starting at 600, last start <= 700 - H
    assert len(ex) == 2 * len(range(600, 700 - H, H))
