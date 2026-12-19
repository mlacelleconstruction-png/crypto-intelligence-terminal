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


# -- Amendment 2 (2026-12-19): code corrected to the protocol ---------------------------------------
def _live_book(seed, n=2200):
    """Made-up snapshots with the live loop's timing: drifting rounds, jitter, gaps, missing assets, NaN."""
    rng = np.random.default_rng(seed)
    start = T0 + np.cumsum(rng.choice([59_000, 60_000, 61_000, 62_500], n, p=[0.1, 0.3, 0.4, 0.2]))
    for at in rng.integers(100, n, 3):
        start[at:] += int(rng.integers(2, 12)) * M                    # collection gaps
    rows = []
    for k, a in enumerate("ABCDEFGH"):
        imb = np.round(np.clip(rng.normal(0, 0.45, (n, 3)), -1, 1), 2)      # rounded: thresholds are hit exactly
        imb[rng.random((n, 3)) < 0.01] = np.nan
        mid = 100 * np.exp(np.cumsum(rng.normal(0, 3, n) + np.roll(np.nan_to_num(imb[:, 1]), 1)) / 1e4)
        rows.append(pd.DataFrame({"asset": a, "ts": start + k * 350 + rng.integers(0, 300, n), "mid": mid,
                                  **{f"imbalance_{x}bp": imb[:, i] for i, x in enumerate(s6.DEPTHS)}})[rng.random(n) > 0.004])
    return pd.concat(rows, ignore_index=True), int(start[0]), int(start[-1]) + M


@pytest.mark.parametrize("seed", range(6))
def test_matches_the_separately_written_version(seed, monkeypatch):
    """study006_reference.py was written from the protocol's text alone. The readings named here are the ones the
    text leaves open (Amendment 2); everything else must agree."""
    import study006_reference as ref
    monkeypatch.setattr(s6, "round_trip_hurdle", lambda: (2.0, "made up"))
    df, start, end = _live_book(seed)
    b = s6.split_bounds(start, end)
    df = df[(df["ts"] < b["val"][1]) | (df["ts"] >= b["test"][0])]    # the round that straddles the end is tested below
    got = s6.analyze_events(s6.build_events(df), start, end)
    want = ref.reference(df, start, end, 2.0, code_readings=("gap_rounds", "day_minimum"))
    near = lambda x, y: (x is None and np.isnan(y)) or x == pytest.approx(y, rel=1e-9, abs=1e-9)
    for r in got["configs"]:
        w = want["configs"][(r["depth"], r["threshold"], r["h"], r["sign"])]
        assert (r["dev_n"], r["val_n"]) == (w["dev_n"], w["val_n"])
        assert near(r["dev_t"], w["dev_t"]) and near(r["val_t"], w["val_t"]) and near(r["val_raw_mean_bps"], w["val_raw_bps"])
    sel = got["selected"]
    assert (sel and (sel["depth"], sel["threshold"], sel["h"], sel["sign"])) == want["selected"]
    assert got["criteria"] == {k: want[k] for k in ("S1", "S2", "S3")}
    assert {k: got["part_a"][k]["pass"] for k in ("A1", "A2")} == want["holm"]
    assert near(got["part_a"]["A1"]["excess"]["t"], want["A1"]["t"])


def test_label_must_end_inside_the_split():
    ts = np.array([0, 60, 121, 181]) * 1000 + T0                     # the 60 s label of 60 s arrives 1 s late
    ev = s6.build_events(pd.DataFrame({"asset": "A", "ts": ts, "mid": [100.0, 101, 102, 103],
                                       **{f"imbalance_{x}bp": 0.9 for x in s6.DEPTHS}}))
    inside = s6.in_split(ev, (T0, T0 + 120_500), 1)
    assert list(inside["ts"]) == [T0]                                # ts + h = 120 s fits, its label at 121 s does not


def test_nothing_after_the_validation_end_is_read():
    df, start, end = _live_book(3)
    stop = s6.split_bounds(start, end)["val"][1]
    df2 = df.copy()
    df2.loc[df2["ts"] >= s6.split_bounds(start, end)["test"][0], "mid"] *= 3
    a, b = (s6.analyze_events(s6.build_events(d), start, end) for d in (df, df2))
    assert a == b
    ev = s6.build_events(df)
    for h in s6.HORIZONS:
        assert s6.in_split(ev, s6.split_bounds(start, end)["val"], h)[f"e{h}"].max() < stop


def test_two_snapshots_in_one_minute_are_taken_in_time_order():
    n = 400                                                          # long enough for an unstable sort to shuffle ties
    ev = pd.DataFrame([{"asset": a, "ts": T0 + i * M + s, "t": (T0 + i * M) // M, "x1": float(s)}
                       for a in "ABCDEFGH" for i in range(n // 8) for s in (30_000, 1_000)])
    assert set(s6.thinned(ev, 1, "x1") / 1e4) == {1_000.0}          # always the earlier one


def test_signals_wait_the_full_time():
    """Amendment 3: 4 min 1 s apart spans five clock minutes but is not five minutes."""
    at = lambda *s: pd.DataFrame({"asset": "A", "ts": [T0 + x * 1000 for x in s], "x5": [float(x) for x in s]})
    assert list(s6.thinned(at(59, 300), 5, "x5") / 1e4) == [59]               # 4 min 1 s: too soon
    assert list(s6.thinned(at(59, 358, 359, 400), 5, "x5") / 1e4) == [59, 359]          # exactly 5 min counts
    two = pd.concat([at(59), at(60).assign(asset="B")], ignore_index=True)
    assert len(s6.thinned(two, 5, "x5")) == 2                                 # each asset has its own clock


def test_counted_labels_never_overlap():
    df, _, _ = _live_book(5)
    ev = s6.build_events(df)
    for h in s6.HORIZONS:
        k = s6.thin(ev[s6.mask(ev, 10, 0.3, 1)], h, f"x{h}")
        for _, g in k.groupby("asset"):
            assert len(g) > 20 and (g["ts"].to_numpy()[1:] >= g[f"e{h}"].to_numpy()[:-1]).all()


def test_an_unmeasurable_cost_raises_the_hurdle(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(s6.study005, "OUT", tmp_path)
    put = lambda costs: (tmp_path / "results.json").write_text(json.dumps({"primary": [{"adopted_cost_bps": c} for c in costs]}))
    put([3, 3, 4, None])
    assert s6.round_trip_hurdle()[0] == 2 * (10 + 3.5)               # dropping the null would give 26
    put([3, None, None])
    assert s6.round_trip_hurdle()[0] == np.inf
