"""Study 012: GUARDIAN high_toxicity veto — off by default, matches pct_288, causal; placebo and ES."""
import numpy as np
import pandas as pd
import pytest

from cit import study012 as s12
from cit.backtest.engine import run_backtest
from cit.config import load_config
from cit.engines import guardian as g
from cit.engines import orderflow as of
from test_toxicity import _frames, _panel

T = 12_000


def _cfg(veto):
    return load_config(overrides={"data": {"assets": ["A", "B", "C"]}, "risk": {"toxicity_veto": veto,
                                  "min_quote_volume_30m": 0.0}, "strategy": {"hold_bars": 12}})


def _setup(seed=5):
    fr = _frames(T, seed=seed, assets=("A", "B", "C"))
    p = _panel(fr)
    return fr, p, s12.candidates(p, 9_500, T, 0)


def test_default_is_off_and_changes_nothing():
    assert load_config().risk.toxicity_veto is False
    _, p, c = _setup()
    a = run_backtest(p, c, _cfg(False), 9_500, T)
    b = run_backtest(p, c, load_config(overrides={"data": {"assets": ["A", "B", "C"]}, "risk": {"min_quote_volume_30m": 0.0},
                                                   "strategy": {"hold_bars": 12}}), 9_500, T)
    pd.testing.assert_frame_equal(a.trades, b.trades)
    assert not a.decisions["reasons"].str.contains("high_toxicity").any()


def test_veto_fires_exactly_on_high_toxicity_and_only_for_entries():
    _, p, c = _setup()
    res = run_backtest(p, c, _cfg(True), 9_500, T)
    pct = of.toxicity_pct(of.toxicity(p, 288))
    assets = {n: i for i, n in enumerate(p.assets)}
    d = res.decisions
    hi = pct[d["t"].to_numpy(), d["asset"].map(assets).to_numpy()] >= 0.90
    assert hi.any() and (~hi).any()
    np.testing.assert_array_equal(d["reasons"].str.contains("high_toxicity").to_numpy(), hi)
    tr = res.trades
    ent = (tr["entry_ts"].to_numpy() - p.ts[0]) // (p.ts[1] - p.ts[0]) - 1       # decision bar = entry bar - 1
    assert (pct[ent, tr["asset"].map(assets).to_numpy()] < 0.90).all()
    assert set(tr["exit_reason"]) - {"STOP", "TARGET", "TIME", "PERIOD_END"} == set()


def test_veto_decision_is_causal():
    fr, p, _ = _setup()
    cut = 10_500
    pert = {}
    rng = np.random.default_rng(1)
    for a, d in fr.items():
        d = d.copy()
        m = d.index >= cut
        d.loc[m, "taker_buy_quote"] = d.loc[m, "quote_volume"] * rng.uniform(0, 1, m.sum())
        d.loc[m, ["open", "high", "low", "close"]] *= 1.05
        pert[a] = d
    p1 = _panel(pert)
    a0 = g.toxicity_pct_288(p)[:cut]
    a1 = g.toxicity_pct_288(p1)[:cut]
    np.testing.assert_array_equal(a0, a1)
    assert not np.array_equal(g.toxicity_pct_288(p)[cut:], g.toxicity_pct_288(p1)[cut:])


def test_unavailable_percentile_never_vetoes():
    _, p, _ = _setup()
    assert g.toxicity_high(p, 100, 0) is None
    c = s12.candidates(p, 300, 2_000, 0)
    gd = run_backtest(p, c, _cfg(True), 300, 2_000)
    assert not gd.decisions["reasons"].str.contains("high_toxicity").any()


def test_placebo_matches_counts_per_asset_with_independent_seed():
    _, p, c = _setup()
    pc, info = s12.placebo(p, c, 3)
    pct = g.toxicity_pct_288(p)
    high = pct[c["t"], c["asset"]] >= 0.90
    for a in range(3):
        assert (c["asset"] == a).sum() - (pc["asset"] == a).sum() == high[c["asset"] == a].sum() == info["matched"][a]
    pc2, _ = s12.placebo(p, c, 3)
    pd.testing.assert_frame_equal(pc, pc2)
    assert not pc.index.equals(c[~high].index)                 # random removal, not the high ones


def test_expected_shortfall_and_bootstrap():
    r = np.arange(1, 101, dtype=float) * -1                    # -1 .. -100
    assert s12.es(r) == pytest.approx(-98.0)                   # worst 5: -100..-96
    assert s12.es(r, np.ones(100) * 3) == pytest.approx(-98.0)
    assert s12.es(np.array([-10.0, 0, 0, 0]), np.array([1, 0, 0, 0])) == pytest.approx(-10.0)
    days = np.arange(10)
    rA = np.random.default_rng(0).normal(0, 1, 500); dA = np.repeat(days, 50)
    bd = s12.boot_delta(rA, dA, rA - 5, dA, days, reps=50)
    assert (bd > 0).all()
