"""Excess-over-drift evaluation and named datasets."""
import numpy as np
import pandas as pd
import pytest

from cit.config import load_config
from cit.data.store import dataset_dir
from cit.evaluation import cross_sectional_mean, forward_return_matrix, signal_quality


def test_forward_return_matrix_and_cross_sectional_mean():
    close = np.array([[100, 200], [101, 198], [102, 202], [103, 204.0]])
    F = forward_return_matrix(close, 2)
    assert np.isclose(F[0, 0], np.log(102 / 100)) and np.isclose(F[1, 1], np.log(204 / 198))
    assert np.isnan(F[2:]).all()
    m = cross_sectional_mean(close, 2)
    assert np.isclose(m[0], (np.log(1.02) + np.log(202 / 200)) / 2) and np.isnan(m[-1])


def test_cross_sectional_mean_ignores_missing_assets():
    close = np.array([[100, np.nan], [110, 50.0], [121, 55.0]])
    m = cross_sectional_mean(close, 1)
    assert np.isclose(m[0], np.log(1.1))                # asset 2 has no label at bar 0


def test_excess_removes_common_market_drift():
    """A long signal on a market that rises for everyone has positive raw return but ~zero excess."""
    rng = np.random.default_rng(0)
    T, A, H = 6000, 4, 6
    common = 0.0004 + 0.001 * rng.standard_normal(T)     # strong shared up-drift
    close = 100 * np.exp(np.cumsum(common[:, None] + 0.001 * rng.standard_normal((T, A)), axis=0))
    F = forward_return_matrix(close, H)
    mkt = cross_sectional_mean(close, H)
    t = np.arange(10, T - H)
    a = rng.integers(0, A, len(t))
    mem = pd.DataFrame({"t": t, "asset": a, "cls": "MATCH", "direction": 1, "p_up": 0.7, "exp_ret": 0.001,
                        "mean_dist": 0.5, "n_eff": 30.0, "n_eff_cluster": 20.0})
    q = signal_quality(mem, F[t, a], H, mkt[t])
    assert q["long_match_thinned"]["t_stat"] > 5                     # raw: drift looks like skill
    assert abs(q["long_match_thinned_excess"]["t_stat"]) < 3         # excess: no skill


def test_named_dataset_paths():
    base = dataset_dir(load_config())
    named = dataset_dir(load_config(overrides={"data": {"dataset": "history_2y"}}))
    assert named.parent == base and named.name == "history_2y"


def test_unknown_data_key_rejected():
    with pytest.raises(ValueError):
        load_config(overrides={"data": {"datset": "typo"}})
