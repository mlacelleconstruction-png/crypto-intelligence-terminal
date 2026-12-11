"""Study 006 (ORDER FLOW, book imbalance): labels, causality, splits, selection, end-to-end power."""
import numpy as np
import pandas as pd
import pytest

from cit import study006 as s6

M = 60_000
T0 = 1_796_900_000_000 // M * M


def test_forward_mid_return_by_hand_and_gaps():
    ts = np.array([0, 60, 120, 300, 360]) * 1000 + T0       # gap between 120 s and 300 s
    mid = np.array([100, 101, 102, 103, 104], float)
    y = s6.forward_mid_return(ts, mid, 1)
    assert y[0] == pytest.approx(np.log(101 / 100))
    assert y[1] == pytest.approx(np.log(102 / 101))
    assert np.isnan(y[2])                                      # next snapshot 3 min later: too late
    assert y[3] == pytest.approx(np.log(104 / 103))
    assert np.isnan(y[4])                                      # future unknown


def test_rounds_group_simultaneous_snapshots():
    ts = np.array([0, 900, 1800, 60_000, 60_700, 120_000]) + T0
    assert list(s6.rounds(ts)) == [0, 0, 0, 1, 1, 2]


def _book(n_min=3000, assets=("A", "B", "C", "D", "E", "F", "G", "H"), beta=0.0, seed=1):
    """Synthetic snapshots; mid's next-minute move = beta * imbalance + noise (bp)."""
    rng = np.random.default_rng(seed)
    rows = []
    for a in assets:
        imb = np.clip(rng.normal(0, 0.45, n_min), -1, 1)
        r = (beta * imb + rng.normal(0, 3, n_min)) / 1e4
        mid = 100 * np.exp(np.concatenate([[0], np.cumsum(r[:-1])]))
        for i in range(n_min):
            rows.append({"asset": a, "ts": T0 + i * M + 500, "mid": mid[i],
                         **{f"imbalance_{x}bp": imb[i] for x in s6.DEPTHS}})
    return pd.DataFrame(rows)


def test_signal_is_causal_labels_are_not_inputs():
    df = _book(400, assets=("A", "B"))
    ev = s6.build_events(df)
    cut = T0 + 200 * M
    df2 = df.copy()
    late = df2["ts"] > cut
    df2.loc[late, "mid"] *= 1.5                                # perturb the future
    df2.loc[late, [f"imbalance_{x}bp" for x in s6.DEPTHS]] = -0.99
    ev2 = s6.build_events(df2)
    early = ev["ts"] <= cut
    for x in s6.DEPTHS:                                        # signals at t never change
        np.testing.assert_array_equal(s6.mask(ev[early], x, 0.5, 1), s6.mask(ev2[early], x, 0.5, 1))
    lbl = early & (ev["ts"] + 15 * M < cut)                    # labels fully before the cut unchanged
    np.testing.assert_allclose(ev.loc[lbl, "y15"], ev2.loc[lbl, "y15"])


def test_excess_is_relative_to_the_round_mean():
    ev = s6.build_events(_book(100, assets=("A", "B")))
    g = ev.dropna(subset=["x1"]).groupby("round")["x1"].sum()
    assert np.allclose(g, 0)


def test_splits_are_ordered_with_embargo():
    b = s6.split_bounds(0, 14 * 86_400_000)
    assert b["dev"][1] + s6.EMBARGO_MIN * M == b["val"][0]
    assert b["val"][1] + s6.EMBARGO_MIN * M == b["test"][0]


def test_selection_cannot_see_validation():
    rows = [{"depth": 10, "threshold": 0.5, "h": 5, "sign": 1, "dev_n": 400, "dev_t": 2.0, "val_t": 9}]
    with pytest.raises(AssertionError):
        s6.select(rows)
    rows = [{"depth": 10, "threshold": 0.5, "h": 5, "sign": 1, "dev_n": 400, "dev_t": 2.0},
            {"depth": 5, "threshold": 0.5, "h": 1, "sign": 1, "dev_n": 400, "dev_t": 2.0},
            {"depth": 5, "threshold": 0.3, "h": 1, "sign": 1, "dev_n": 100, "dev_t": 9.0}]
    assert s6.select(rows)["h"] == 1                           # tie -> smaller horizon; n < 300 ignored


def test_end_to_end_finds_a_planted_effect_and_not_noise():
    start, end = T0, T0 + 3000 * M
    planted = s6.analyze_events(s6.build_events(_book(beta=1.5)), start, end)
    assert planted["part_a"]["A2"]["mean_rho"] > 0
    assert planted["criteria"]["S1"] and planted["criteria"]["S3"]
    assert not planted["criteria"]["S2"]                      # bp-sized effects never beat 26 bp
    assert planted["test_split"] == "SEALED"
    noise = s6.analyze_events(s6.build_events(_book(beta=0.0, seed=2)), start, end)
    assert not noise["all_pass"]


def test_analyze_refuses_before_window(monkeypatch):
    monkeypatch.setattr(s6.study005, "load_v2", lambda cfg: _book(50, assets=("A",)))
    with pytest.raises(SystemExit):
        s6.analyze(cfg=object(), now_ms=T0 + 86_400_000, write=False)


# -- Amendment 1 (2026-12-11): order, run once, test rule, clustered t --------------------------
def test_analyze_needs_study005_results_first(tmp_path, monkeypatch):
    monkeypatch.setattr(s6.study005, "OUT", tmp_path / "s5")
    monkeypatch.setattr(s6, "OUT", tmp_path / "s6")
    with pytest.raises(SystemExit, match="study 005"):
        s6.analyze(cfg=object(), now_ms=T0 + 40 * 86_400_000, write=False)
    (tmp_path / "s5").mkdir(); (tmp_path / "s5" / "results.json").write_text("{}")
    (tmp_path / "s6").mkdir(); (tmp_path / "s6" / "results.json").write_text("{}")
    with pytest.raises(SystemExit, match="run once"):
        s6.analyze(cfg=object(), now_ms=T0 + 40 * 86_400_000, write=True)


def test_clustered_t_by_hand():
    r = np.array([1.0, 3.0, 2.0, 6.0])
    g = np.array([0, 0, 1, 1])
    u = r - r.mean()                                   # cluster sums: -2, 2
    se = np.sqrt(2 / 1 * (4 + 4)) / 4
    assert s6.clustered_t(r, g)["t"] == pytest.approx(round(r.mean() / se, 4))
    assert s6.clustered_t(r, np.zeros(4))["t"] is None  # one cluster: undefined


def test_results_carry_test_rule_and_exploratory_fields():
    start, end = T0, T0 + 3000 * M
    res = s6.analyze_events(s6.build_events(_book(beta=1.5)), start, end)
    assert "excess t > 1.96" in res["test_rule"] and "expected to fail" in res["s2_expectation"]
    assert res["part_a"]["A1"]["exploratory_day_clustered"]["clusters"] >= 1
    sv = res["selected_val"]
    assert "exploratory_day_clustered" in sv and sv["exploratory_raw_over_hurdle"] is not None
    assert res["test_split"] == "SEALED"
