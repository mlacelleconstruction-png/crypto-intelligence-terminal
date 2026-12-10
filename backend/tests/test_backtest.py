import dataclasses

import numpy as np
import pandas as pd
import pytest

from cit.backtest.engine import run_backtest
from cit.backtest.metrics import buy_and_hold, compute_metrics
from cit.config import load_config
from conftest import flat_ohlc, make_panel


def cand(t, asset=0, direction=1, score=1.0, exp_ret=0.01):
    return pd.DataFrame([{"t": t, "asset": asset, "direction": direction, "score": score, "exp_ret": exp_ret}])


def configured(fee=10.0, hs=1.0, slip=2.0, **strategy):
    cfg = load_config()
    cfg.execution = dataclasses.replace(cfg.execution, fee_bps=fee, half_spread_bps=hs, slippage_bps=slip)
    cfg.strategy = dataclasses.replace(cfg.strategy, **strategy) if strategy else cfg.strategy
    return cfg


def test_no_candidates_keeps_capital():
    p = make_panel({"A": flat_ohlc(100)})
    cfg = configured()
    r = run_backtest(p, pd.DataFrame(columns=["t", "asset", "direction", "score", "exp_ret"]), cfg, 10, 100)
    assert np.allclose(r.equity, cfg.execution.starting_capital) and len(r.trades) == 0


def test_next_open_entry_time_exit_and_costs_by_hand():
    T = 60
    o = flat_ohlc(T, 100.0)
    o[21] = [101, 101, 101, 101]          # bar after the signal: fill at this open
    o[22:27] = [101, 101, 101, 101]
    o[26] = [101, 102, 101, 102]           # time exit at close of bar 21 + 6 - 1 = 26
    p = make_panel({"A": o})
    cfg = configured(fee=10, hs=1, slip=2, stop_loss_bps=500, take_profit_bps=500, hold_bars=6)
    r = run_backtest(p, cand(20), cfg, 10, T)
    tr = r.trades.iloc[0]
    k = 3 / 1e4
    entry_eff = 101 * (1 + k)
    notional = 0.10 * 10_000
    qty = notional / entry_eff
    exit_eff = 102 * (1 - k)
    expected = qty * (exit_eff - entry_eff) - 0.001 * qty * entry_eff - 0.001 * qty * exit_eff
    assert tr["entry_px"] == 101 and tr["exit_px"] == 102 and tr["exit_reason"] == "TIME"
    assert tr["bars_held"] == 6
    assert tr["net_pnl"] == pytest.approx(expected)
    assert r.equity[-1] == pytest.approx(10_000 + expected)


def test_stop_checked_before_target_in_same_bar():
    T = 40
    o = flat_ohlc(T, 100.0)
    o[11] = [100, 103, 97, 100]            # both +120bp target and -80bp stop inside the entry bar
    p = make_panel({"A": o})
    r = run_backtest(p, cand(10), configured(), 5, T)
    assert r.trades.iloc[0]["exit_reason"] == "STOP"
    assert r.trades.iloc[0]["exit_px"] == pytest.approx(100 * (1 - 0.008))


def test_gap_through_stop_fills_at_worse_open():
    T = 40
    o = flat_ohlc(T, 100.0)
    o[12] = [95, 95, 94, 95]               # opens 5% below a 0.8% stop
    p = make_panel({"A": o})
    r = run_backtest(p, cand(10), configured(), 5, T)
    assert r.trades.iloc[0]["exit_px"] == 95


def test_take_profit_fill_is_exact_target():
    T = 40
    o = flat_ohlc(T, 100.0)
    o[13] = [100, 101.5, 100, 101]
    p = make_panel({"A": o})
    r = run_backtest(p, cand(10), configured(), 5, T)
    assert r.trades.iloc[0]["exit_reason"] == "TARGET" and r.trades.iloc[0]["exit_px"] == pytest.approx(101.2)


def test_guardian_vetoes():
    T = 60
    p = make_panel({a: flat_ohlc(T) for a in "ABCDEF"})
    cfg = configured()
    many = pd.concat([cand(20, asset=a) for a in range(6)])
    r = run_backtest(p, many, cfg, 10, T)
    assert len(r.trades) == 4                                     # max_positions = 4 (0.1 each, 0.5 exposure cap)
    assert r.decisions["reasons"].str.contains("max_positions").sum() == 2

    short = run_backtest(p, cand(20, direction=-1), cfg, 10, T)
    assert len(short.trades) == 0 and "short_not_allowed" in short.decisions["reasons"].iloc[0]

    late = run_backtest(p, cand(T - 3), cfg, 10, T)
    assert "insufficient_time_before_period_end" in late.decisions["reasons"].iloc[0]

    cfg_stop = configured(); cfg_stop.risk = dataclasses.replace(cfg_stop.risk, emergency_stop=True)
    assert "emergency_stop" in run_backtest(p, cand(20), cfg_stop, 10, T).decisions["reasons"].iloc[0]

    dup = run_backtest(p, pd.concat([cand(20), cand(21)]), cfg, 10, T)
    assert "position_already_open" in dup.decisions["reasons"].iloc[1]


def test_guardian_rejects_invalid_data_and_illiquid_assets():
    T = 60
    o = flat_ohlc(T)
    o[18] = [np.nan] * 4
    p = make_panel({"A": o})
    r = run_backtest(p, cand(20), configured(), 10, T)
    assert "invalid_or_stale_data" in r.decisions["reasons"].iloc[0]
    thin = make_panel({"A": flat_ohlc(T)}, quote_volume=10.0)
    r2 = run_backtest(thin, cand(20), configured(), 10, T)
    assert "insufficient_liquidity" in r2.decisions["reasons"].iloc[0]


def test_daily_loss_limit_blocks_new_entries():
    T = 100
    o = flat_ohlc(T)
    o[11] = [100, 100, 60, 60]             # -40% crash inside the entry bar
    o[12:] = [60, 60, 60, 60]
    p = make_panel({"A": o, "B": flat_ohlc(T)})
    cfg = configured(stop_loss_bps=10_000)  # stop disabled: 40% loss on a 20% position = -8% equity
    cfg.execution = dataclasses.replace(cfg.execution, position_fraction=0.2)
    # fixture starts 22:15 UTC, so bar 18 (23:45) is still the same UTC day
    r = run_backtest(p, pd.concat([cand(10), cand(18, asset=1)]), cfg, 5, T)
    assert "daily_loss_limit" in r.decisions["reasons"].iloc[-1]


def test_leverage_cannot_be_enabled():
    with pytest.raises(ValueError):
        load_config(overrides={"risk": {"allow_leverage": True}})
    with pytest.raises(ValueError):
        load_config(overrides={"project": {"mode": "live"}})


def test_metrics_and_buy_and_hold():
    T = 50
    o = np.column_stack([np.linspace(100, 110, T)] * 4)
    p = make_panel({"A": o})
    bh = buy_and_hold(p, 0, T, 1000, fee_bps=0, slip_bps=0)
    assert bh["return_pct"] == pytest.approx(10.0)
    eq = np.array([100.0, 110, 99, 120])
    trades = pd.DataFrame({"net_pnl": [10, -5, 15], "notional": [100] * 3, "bars_held": [6] * 3,
                           "fees": [0.1] * 3, "spread_slippage": [0.05] * 3, "gross_pnl": [10.3, -4.7, 15.3],
                           "exit_reason": ["TIME"] * 3, "direction": [1] * 3})
    m = compute_metrics(eq, trades, pd.DataFrame(), 100.0)
    assert m["win_rate_pct"] == pytest.approx(200 / 3)
    assert m["profit_factor"] == pytest.approx(5.0)
    assert m["expectancy_per_trade"] == pytest.approx(20 / 3)
    assert m["max_drawdown_pct"] == pytest.approx(-10.0)
    assert m["avg_trade_minutes"] == 30


def test_guardian_window_check_matches_full_validity_matrix():
    """The fast per-window data check must agree with Panel.valid on every window."""
    from cit.engines.guardian import _window_valid
    rng = np.random.default_rng(3)
    p = make_panel({"A": flat_ohlc(60), "B": flat_ohlc(60)})
    for arr in (p.open, p.high, p.low, p.close, p.volume):
        arr[rng.random(arr.shape) < 0.03] = np.nan
    full = p.valid
    for a in range(2):
        for lo in range(0, 55):
            for hi in range(lo + 1, 61):
                assert _window_valid(p, lo, hi, a) == bool(full[lo:hi, a].all())
