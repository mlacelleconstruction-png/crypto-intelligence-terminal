"""Walk-forward optimisation: fold geometry, allowlist, no look-ahead, the cash rule, baselines."""
import numpy as np
import pytest

from cit import wfo
from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.data.synthetic import synthetic_frames

STEP = 300_000
ASSETS = ["AAA", "BBB", "CCC", "DDD"]
COMBOS = [{"momentum.family": f, "momentum.param": p, "momentum.sign": s, "momentum.threshold": 1.0}
          for f in ("trend", "rel") for p in (12, 48) if not (f == "rel" and p == 12) for s in (1, -1)]


def _panel(frames=None, n=6000, seed=3):
    frames = frames or synthetic_frames(ASSETS, n, seed=seed)
    last = int(frames["AAA"]["ts"].iloc[-1]) + STEP
    return build_panel(frames, STEP, KIND_SYNTHETIC, "t", now_ms=last), frames


def _base(free=True, **strategy):
    """Zero costs (in the base only; combos can never vary them) so configurations actually trade."""
    exe = {"fee_bps": 0.0, "half_spread_bps": 0.0, "slippage_bps": 0.0} if free else {}
    return load_config(overrides={"data": {"assets": ASSETS}, "strategy": {"name": "momentum_engine", **strategy},
                                  "execution": exe, "momentum": {"min_history": 20}}).to_dict()


def test_folds_never_overlap_and_training_precedes_testing():
    f = wfo.make_folds(100, 1000, 300, 200)
    assert [(x.train_start, x.test_start, x.test_end) for x in f] == [(100, 400, 600), (300, 600, 800), (500, 800, 1000)]
    for a, b in zip(f, f[1:]):
        assert a.test_end == b.test_start
    with pytest.raises(wfo.WfoError):
        wfo.make_folds(0, 100, 80, 40)


def test_only_strategy_parameters_may_vary():
    base = _base()
    for bad in ({"execution.fee_bps": 0.0}, {"risk.max_drawdown_frac": 0.9}, {"data.assets": ["AAA"]},
                {"strategy.allow_short": True}, {"momentum.family": "astrology"}):
        with pytest.raises(wfo.WfoError):
            wfo.configs(base, [bad])
    with pytest.raises(wfo.WfoError):
        wfo.configs(_base() | {"strategy": {**_base()["strategy"], "name": "memory_match"}}, [{}])
    assert len(wfo.configs(base, COMBOS)) == len(COMBOS)


def test_choices_never_depend_on_the_future():
    p, frames = _panel()
    base = _base(hold_bars=12)
    lo, hi, W, S = 700, 6000, 1500, 700
    r0 = wfo.walk_forward(p, base, COMBOS, lo, hi, W, S, random_draws=50)
    folds = wfo.make_folds(lo, hi, W, S)
    k = 2
    cut = folds[k].test_start                               # change everything from fold k's test window on
    pert = {}
    rng = np.random.default_rng(7)
    for a, d in frames.items():
        d = d.copy()
        m = d.index >= cut
        for c in ("open", "high", "low", "close"):
            d.loc[m, c] *= np.exp(rng.normal(0, 0.03, m.sum()))
        d.loc[m, "high"] = d.loc[m, ["open", "high", "low", "close"]].max(axis=1)
        d.loc[m, "low"] = d.loc[m, ["open", "high", "low", "close"]].min(axis=1)
        pert[a] = d
    p1, _ = _panel(pert)
    r1 = wfo.walk_forward(p1, base, COMBOS, lo, hi, W, S, random_draws=50)
    np.testing.assert_array_equal(r0["train_matrix"][: k + 1], r1["train_matrix"][: k + 1])
    assert list(r0["folds"]["chosen_config"][: k + 1]) == list(r1["folds"]["chosen_config"][: k + 1])
    np.testing.assert_array_equal(r0["test_matrix"][:k], r1["test_matrix"][:k])   # earlier tests untouched
    s = r0["summary"]
    assert s["folds"] == len(folds) and s["random_p05"] <= s["random_mean"] <= s["random_p95"]
    assert s["hindsight_total_net"] >= max(s["wfo_total_net"], s["random_p95"]) - 1e-9
    assert s["folds_in_cash"] < s["folds"] and s["wfo_trades"] > 0          # the optimiser really chose


def test_cash_when_nothing_made_money_in_training():
    p, _ = _panel(n=4000)
    base = _base(hold_bars=12)
    r = wfo.walk_forward(p, base, COMBOS, 700, 4000, 1200, 700, random_draws=20)
    f = r["folds"]
    for i, row in f.iterrows():
        if r["train_matrix"][i].max() <= 0:
            assert row["chosen_config"] == "CASH" and row["wfo_test_net"] == 0.0 and row["wfo_test_trades"] == 0
        else:
            g = int(np.argmax(r["train_matrix"][i]))
            assert row["chosen"] == g and row["wfo_test_net"] == r["test_matrix"][i, g]
    assert r["summary"]["wfo_total_net"] == pytest.approx(f["wfo_test_net"].sum())
    assert (f["chosen_config"] != "CASH").any()
    r2 = wfo.walk_forward(p, _base(free=False, hold_bars=12), COMBOS, 700, 4000, 1200, 700, random_draws=20)
    assert (r2["folds"]["chosen_config"] == "CASH").all() and r2["summary"]["wfo_total_net"] == 0.0
