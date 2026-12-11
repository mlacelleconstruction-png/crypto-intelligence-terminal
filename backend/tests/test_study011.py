"""Study 011: same features and statistic as study 009, Holm step-down, fixed hypotheses."""
import numpy as np
import pytest

from cit import study009 as s9
from cit import study011 as s11
from test_toxicity import _frames, _panel


def test_features_and_estimates_identical_to_study009():
    p = _panel(_frames(80_000, seed=4, assets=("A", "B", "C")))
    ref, ev = s9.Evaluator(p), s11.evaluator(p)
    for H in s9.HORIZONS:
        np.testing.assert_array_equal(ref.y[H], ev.y[H])
    for n in ref.pct:
        np.testing.assert_array_equal(ref.pct[n], ev.pct[n])
    np.testing.assert_array_equal(ref.lrx, ev.lrx)
    rng = [(60_000, 80_000)]
    for c in s11.F.values():
        assert ref.evaluate(c, rng) == ev.evaluate(c, rng)


def test_holm_step_down():
    assert s11.holm({"a": 0.01, "b": 0.04}) == {"a": True, "b": True}
    assert s11.holm({"a": 0.03, "b": 0.04}) == {"a": False, "b": False}     # smallest needs < 0.025
    assert s11.holm({"a": 0.001, "b": 0.06}) == {"a": True, "b": False}
    assert s11.p_one_sided(1.6449) == pytest.approx(0.05, abs=1e-4) and s11.p_one_sided(None) == 1.0


def test_hypotheses_are_the_preregistered_ones():
    assert s11.F == {"F1_replication": {"n": 288, "q": 0.90, "H": 12}, "F2_economic": {"n": 288, "q": 0.90, "H": 48}}
    assert s11.EVAL_FROM_MS == 1_789_862_400_000 and s11.ECON_MIN == 10.0
