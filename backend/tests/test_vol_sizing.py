"""Volatility-targeted sizing (execution.sizing = "vol_target"); default "fixed" is unchanged."""
import dataclasses

import numpy as np
import pandas as pd
import pytest

from cit.backtest.engine import position_notional, realized_vol_bps, run_backtest
from cit.config import load_config
from conftest import make_panel

L = 48


def noisy(T, sigma_bp, seed=0, price=100.0):
    r = np.random.default_rng(seed).normal(0, sigma_bp / 1e4, T)
    c = price * np.exp(np.cumsum(r))
    o = np.r_[price, c[:-1]]
    return np.c_[o, np.maximum(o, c) * 1.0001, np.minimum(o, c) * 0.9999, c]


def vcfg(**kw):
    cfg = load_config()
    cfg.execution = dataclasses.replace(cfg.execution, sizing="vol_target", vol_lookback_bars=L, **kw)
    return cfg


def test_default_is_fixed_and_unchanged():
    cfg = load_config()
    assert cfg.execution.sizing == "fixed"
    p = make_panel({"A": noisy(200, 50)})
    assert position_notional(cfg.execution, cfg.risk, p, 150, 0, 10_000.0) == pytest.approx(1_000.0)


def test_size_scales_inversely_with_volatility_and_is_clipped():
    cfg = vcfg(vol_target_bps=15.0)
    p = make_panel({"calm": noisy(300, 3, 1), "mid": noisy(300, 20, 2), "wild": noisy(300, 200, 3)})
    n = [position_notional(cfg.execution, cfg.risk, p, 250, a, 10_000.0) for a in range(3)]
    s_mid = realized_vol_bps(p, 250, 1, L, 0.8)
    assert n[1] == pytest.approx(1_000.0 * 15.0 / s_mid)
    assert n[0] > n[1] > n[2]
    assert n[0] == pytest.approx(min(2.0 * 1_000.0, cfg.risk.max_position_fraction * 10_000.0))
    assert n[2] == pytest.approx(0.5 * 1_000.0)


def test_cap_at_max_position_fraction():
    cfg = vcfg(vol_max_mult=5.0)
    p = make_panel({"A": noisy(300, 1, 4)})
    assert position_notional(cfg.execution, cfg.risk, p, 250, 0, 10_000.0) == pytest.approx(
        cfg.risk.max_position_fraction * 10_000.0)


def test_causality_future_prices_do_not_change_size():
    cfg = vcfg()
    base = noisy(300, 20, 5)
    alt = base.copy()
    alt[201:] *= np.linspace(1, 3, len(alt) - 201)[:, None]       # perturb everything after close t=200
    a = position_notional(cfg.execution, cfg.risk, make_panel({"A": base}), 200, 0, 10_000.0)
    b = position_notional(cfg.execution, cfg.risk, make_panel({"A": alt}), 200, 0, 10_000.0)
    assert a == b


def test_missing_history_means_no_trade_not_a_guess():
    cfg = vcfg()
    o = noisy(300, 20, 6)
    o[150:200] = np.nan                                   # most of the window before t=200 missing
    p = make_panel({"A": o})
    assert position_notional(cfg.execution, cfg.risk, p, 200, 0, 10_000.0) is None
    assert position_notional(cfg.execution, cfg.risk, p, 20, 0, 10_000.0) is None   # warm-up
    cand = pd.DataFrame([{"t": 200, "asset": 0, "direction": 1, "score": 1.0, "exp_ret": 0.01}])
    r = run_backtest(p, cand, cfg, 100, 300)
    d = pd.DataFrame(r.decisions)
    assert len(r.trades) == 0 and d.iloc[0]["reasons"] == "vol_unavailable" and d.iloc[0]["source"] == "SIZING"


def test_backtest_uses_the_sized_notional():
    cfg = vcfg(vol_target_bps=15.0)
    p = make_panel({"A": noisy(300, 30, 7)})
    cand = pd.DataFrame([{"t": 200, "asset": 0, "direction": 1, "score": 1.0, "exp_ret": 0.01}])
    r = run_backtest(p, cand, cfg, 100, 300)
    want = position_notional(cfg.execution, cfg.risk, p, 200, 0, 10_000.0)
    assert len(r.trades) == 1 and r.trades.iloc[0]["notional"] == pytest.approx(want)
    assert want < 1_000.0


@pytest.mark.parametrize("bad", [{"sizing": "kelly"}, {"vol_target_bps": 0.0}, {"vol_min_mult": 3.0},
                                 {"vol_lookback_bars": 5}, {"vol_min_valid": 0.0}])
def test_config_rejects_bad_sizing(bad):
    with pytest.raises(ValueError):
        load_config(overrides={"execution": bad})
