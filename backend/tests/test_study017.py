"""Study 017 runner (reports/study_017_protocol.md): constants, causality, the left-out weeks, hand-checked median,
buffer and timing rules, planted effects, the verdict table, run-once guard. Synthetic data only: written before any
funding history for 2024-09-20 .. 2026-12-01 was downloaded."""
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from cit import study015 as s15
from cit import study017 as s17
from cit.config import ROOT
from cit.data.store import KIND_SYNTHETIC, Panel
from cit.splits import make_splits

ASSETS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"]
A, STEP, DAY_MS, WEEK_MS = len(ASSETS), 300_000, s15.DAY_MS, s15.WEEK_MS
M0 = s17.SEGMENTS[0].first_ms                        # Monday 2024-09-23
SIDE = 13e-4


def _d(ms):
    return pd.Timestamp(int(ms), unit="ms")


def synth(n_weeks=115, seed=0, edge=0.0, noise=0.03, winner=None, drift=0.0):
    """Continuous 5m panel from M0 - 3 d, and 8-hourly funding from 70 weeks before M0.
    edge: added to the weekly return of the 2 coins with the lowest funding of the 7 days BEFORE the week.
    winner: coin whose funding is always lowest and whose weekly return gets `drift`."""
    rng = np.random.default_rng(seed)
    g = rng.normal(0, 1e-4, (70 + n_weeks + 2, A))                # level of the 7 days ending at M0 + (i - 70) weeks
    if winner is not None:
        g[:, winner] = -1e-3
    ts = M0 - 3 * DAY_MS + STEP * np.arange((3 + 7 * n_weeks + 3) * 288, dtype="int64")
    wk = (ts - M0 - STEP) // WEEK_MS                              # a week runs from Monday 00:05 to Monday 00:05
    r = rng.normal(0, noise, (n_weeks + 2, A))
    for w in range(n_weeks):
        r[w + 1, np.argsort(g[70 + w], kind="stable")[:2]] += edge
    if winner is not None:
        r[:, winner] += drift
    bar = r[np.clip(wk + 1, 0, n_weeks + 1)] / 2016
    logo = np.log(100.0) + np.vstack([np.zeros((1, A)), np.cumsum(bar, axis=0)[:-1]])
    o, c = np.exp(logo), np.exp(logo + bar)
    panel = Panel(ts=ts, assets=list(ASSETS), open=o, high=np.maximum(o, c) * 1.00001, low=np.minimum(o, c) * 0.99999,
                  close=c, volume=np.full_like(o, 1000.0), quote_volume=np.full_like(o, 1e9), kind=KIND_SYNTHETIC,
                  source="test", step_ms=STEP, reports={})
    t8 = M0 - 71 * WEEK_MS + 8 * 3_600_000 * np.arange(21 * len(g), dtype="int64")
    funding = {a: (t8, np.repeat(g[:, j], 21) + rng.normal(0, 1e-7, len(t8))) for j, a in enumerate(ASSETS)}
    return panel, funding


def cut(panel, segments=s17.SEGMENTS):
    return [s17.cut_panel(panel, s) for s in segments]


def iso(ms):
    return _d(ms).strftime("%Y-%m-%d %H:%M")


def short_segments(n_a=8, gap=3, n_b=4):
    end_a, first_b = M0 + n_a * WEEK_MS, M0 + (n_a + gap) * WEEK_MS
    return (s17.Segment("A", "x", M0, n_a, iso(M0 - 3 * DAY_MS), iso(end_a + 12 * STEP)),
            s17.Segment("B", "x", first_b, n_b, iso(first_b - 12 * STEP), iso(first_b + n_b * WEEK_MS + 290 * STEP)))


def ev(panel, funding, **kw):
    kw = {"n_random": 20, "guardian": False} | kw
    return s17.evaluate(cut(panel), funding, **kw)


@pytest.fixture(scope="module")
def plain():
    return synth(seed=1)


# ---------------------------------------------------------------- constants and cuts
def test_constants_match_protocol():
    a, b = s17.SEGMENTS
    assert [(_d(s.first_ms), s.weeks) for s in (a, b)] == [(pd.Timestamp("2024-09-23"), 83), (pd.Timestamp("2026-09-21"), 11)]
    assert all(_d(s.first_ms).day_name() == "Monday" for s in (a, b))
    assert _d(a.first_ms + 82 * WEEK_MS) == pd.Timestamp("2026-04-20") and _d(a.first_ms + 83 * WEEK_MS) == pd.Timestamp("2026-04-27")
    assert _d(b.first_ms + 10 * WEEK_MS) == pd.Timestamp("2026-11-30") and _d(b.first_ms + 11 * WEEK_MS) == pd.Timestamp("2026-12-07")
    assert (b.first_ms - a.first_ms) // WEEK_MS - a.weeks == 21                       # left-out Mondays
    assert (a.dataset, b.dataset) == ("history_2y", "forward_2026q4")
    assert (s17.SEED, s17.N_RANDOM, s17.NW_LAGS, s17.MED_PREV, s17.QUAD, s17.KEEP_RANK, s17.PAIR) == (17, 1000, 4, 52, 4, 5, 2)
    assert (s17.MIN_WEEKS, s17.DEGEN_CHANGE, s17.Z_CRIT, s17.ALPHA, s17.BLOCK_EDGES) == (80, 0.10, 1.645, 0.05, (31, 62))
    h1 = json.loads((ROOT / "reports" / "study_015" / "summary.json").read_text())["hypotheses"]["H1"]
    assert s17.GROSS_REF == h1["estimate"]
    assert [_d(x) for x in s17.OVERLAP_MS] == [pd.Timestamp("2023-09-01"), pd.Timestamp("2024-09-20")]


def test_segment_a_ends_where_the_used_test_split_begins(cfg):
    test = make_splits(210_240, cfg.splits)["test"]                                    # history_2y: 210,240 bars
    assert pd.Timestamp("2024-09-20") + pd.Timedelta(minutes=5 * test.start) == pd.Timestamp(s17.SEGMENTS[0].hi)


def test_left_out_weeks_cannot_change_any_result(plain):
    panel, funding = plain
    p = cut(panel)
    assert p[0].ts[-1] < s17._ms("2026-04-27 01:00") and p[1].ts[0] == s17._ms("2026-09-20 23:00")
    gone = (panel.ts > s17._ms("2026-04-27 00:05")) & (panel.ts < s17._ms("2026-09-21 00:00"))
    rng = np.random.default_rng(3)
    f = np.exp(rng.normal(0, 0.5, (gone.sum(), A)))
    bad = {k: getattr(panel, k).copy() for k in ("open", "high", "low", "close")}
    for k in bad:
        bad[k][gone] *= f
    r0, r1 = ev(panel, funding), ev(replace(panel, **bad), funding)
    assert json.dumps(r0["summary"], default=s15._json) == json.dumps(r1["summary"], default=s15._json)
    pd.testing.assert_frame_equal(r0["weekly"], r1["weekly"])
    assert r0["summary"]["weeks"] == 94 and r0["summary"]["missing"]["outcomes"] == 0
    assert not r0["weekly"]["decision"].between(pd.Timestamp("2026-04-27"), pd.Timestamp("2026-09-14")).any()


# ---------------------------------------------------------------- signals
def test_causality_picks_ignore_the_future(plain):
    panel, funding = plain
    w = 60
    t = M0 + w * WEEK_MS
    rng = np.random.default_rng(4)
    late = panel.ts > t                                                              # bars after the decision bar
    noisy = {k: np.where(late[:, None], getattr(panel, k) * np.exp(rng.normal(0, 0.3, panel.open.shape)), getattr(panel, k))
             for k in ("open", "high", "low", "close")}
    f2 = {a: (tt, np.where(tt >= t, rr * -50 + 1e-3 * rng.normal(size=len(rr)), rr)) for a, (tt, rr) in funding.items()}
    cols = ["H1_coins", "H2_coins", "H3_coins"]
    a = ev(panel, funding, n_random=2)["weekly"][cols]
    b = ev(replace(panel, **noisy), f2, n_random=2)["weekly"][cols]
    assert a.iloc[:w + 1].equals(b.iloc[:w + 1]) and not a.iloc[w + 1:].equals(b.iloc[w + 1:])


def test_h1_equals_study_015_code(plain):
    panel, funding = plain
    k, n = 9, 40                                             # study 015's code needs 56 days before its first week
    ref = s15.evaluate(panel, funding, first_ms=M0 + k * WEEK_MS, n_weeks=n, n_random=2, guardian=False)["weekly"]
    mine = ev(panel, funding, n_random=2)["weekly"].iloc[k:k + n].reset_index(drop=True)
    assert list(mine["H1_coins"]) == list(ref["H1_pair"]) and list(mine["decision"]) == list(ref["decision"])
    np.testing.assert_allclose(mine["H1_x"], ref["H1_x"], rtol=0, atol=1e-15)
    np.testing.assert_allclose(mine["H1_r_net"][1:-1], ref["H1_r_net"][1:-1], rtol=0, atol=1e-15)     # no entry/exit week


def test_r7_is_f7_minus_the_median_of_the_previous_52_mondays():
    vals = np.arange(60, dtype=float) ** 1.5 * np.where(np.arange(60) % 3, 1, -1)    # F7 at M0 + (i - 59) weeks
    times = M0 + (np.arange(60) - 59) * WEEK_MS - DAY_MS                              # one print per 7-day window
    t0 = np.array([times[0] - 3 * WEEK_MS])                                           # an earlier print: eligible throughout
    f = {"BTC": (np.concatenate([t0, times]), np.concatenate([[0.0], vals])),
         "ETH": (np.delete(times, 20), np.delete(vals, 20)),                          # one of the 52 Mondays has no print
         "SOL": (times[20:], vals[20:])}                                              # history too short
    got = s17.r7_at(f, ["BTC", "ETH", "SOL"], np.array([M0]))
    prev = sorted(vals[7:59])
    assert len(prev) == 52 and got[0, 0] == pytest.approx(vals[59] - (prev[25] + prev[26]) / 2)
    assert np.isnan(got[0, 1]) and np.isnan(got[0, 2])


def test_buffer_rule_by_hand():
    s = np.array([1.0, 2, 3, 4, 5, 6, 7, 8])
    assert s17.pick_buffered(s, []) == [0, 1, 2, 3]
    assert s17.pick_buffered(s, [4, 5, 6, 7]) == [4, 0, 1, 2]                        # rank 5 stays, 6-8 go
    assert set(s17.pick_buffered(s, [1, 2, 3, 4])) == {1, 2, 3, 4}                    # rank 1 not held: no swap
    assert set(s17.pick_buffered(s, [1, 2, 3, 5])) == {1, 2, 3, 0}
    nan = s.copy(); nan[[0, 1]] = np.nan
    assert s17.pick_buffered(nan, [0, 5, 6]) == [5, 6, 2, 3]                          # ranks among eligible coins only
    assert s17.pick_buffered(np.array([1.0, np.nan, 2, np.nan]), [1]) == [0, 2]


def test_h3_starts_each_segment_with_the_four_lowest_coins():
    for seed in (1, 12, 13):
        panel, funding = synth(seed=seed)
        wk = ev(panel, funding, n_random=2)["weekly"]
        f7 = wk[[f"F7_{a}" for a in ASSETS]].to_numpy()
        for w in (0, 83):                                                            # first week of A and of B
            assert set(wk["H3_coins"][w].split("+")) == {ASSETS[a] for a in np.argsort(f7[w])[:4]}


# ---------------------------------------------------------------- timing, costs, random sets
def test_timing_component_by_hand():
    E = np.array([[0.04, -0.04, 0.0], [-0.02, 0.02, 0.0]])
    Wt = np.array([[0.5, 0.0, 0.5], [0.0, 0.5, 0.5]])                                # each week the winner and coin 2
    T, fixed = s17.timing_component(Wt, E)                                           # x = 2 %, 1 %; f = 1/4, 1/4, 1/2
    assert fixed == pytest.approx(0.25 * 0.01 + 0.25 * -0.01) and T == pytest.approx(0.015)
    always = np.tile([0.5, 0.5, 0.0], (2, 1))
    assert s17.timing_component(always, E)[0] == pytest.approx(0.0)


def test_always_winning_coin_adds_nothing_to_timing():
    panel, funding = synth(seed=6, winner=4, drift=0.04)
    r = ev(panel, funding)
    h, wk = r["summary"]["hypotheses"]["H1"], r["weekly"]
    assert wk["H1_coins"].str.contains("BNB").all() and h["S"] and h["E2"]
    assert h["E5_timing"] + h["E5_fixed_holdings"] == pytest.approx(h["estimate"])
    c = r["summary"]["descriptive"]["by_coin"]["BNB"]
    assert c["H1_mean_excess_when_held"] == pytest.approx(c["mean_weekly_excess_all_weeks"])      # its share of T is 0
    assert h["E5_fixed_holdings"] > 0.8 * h["estimate"] and abs(h["E5_timing"]) < 0.2 * h["estimate"]


def test_each_segment_pays_its_own_entry_and_exit():
    seg_of = np.array([0, 0, 0, 1, 1])
    r = s17.simulate_segments(np.tile([0.5, 0.5], (5, 1)), np.zeros((5, 2)), seg_of, SIDE)
    assert np.log1p(r["r_net"]).sum() == pytest.approx(4 * np.log(1 - SIDE)) and list(r["turnover"]) == [1, 0, 0, 1, 0]


def test_random_sets_swap_as_many_coins_in_the_same_weeks():
    rng = np.random.default_rng(0)
    seg_of = np.repeat([0, 1], [20, 10])
    for k in (2, 4):
        picks = [sorted(int(a) for a in rng.choice(8, k, replace=False)) for _ in range(30)]
        picks[5] = picks[4]
        rp = s17.random_picks(picks, [np.arange(8)] * 30, seg_of, rng)
        for w in range(30):
            assert len(set(rp[w])) == k
            if w and seg_of[w] == seg_of[w - 1]:
                assert len(set(rp[w]) - set(rp[w - 1])) == len(set(picks[w]) - set(picks[w - 1]))
    rp = s17.random_picks([[0, 1], [0, 2], [2, 3]], [np.arange(8), np.array([0, 2]), np.arange(2, 8)], np.zeros(3), rng)
    assert set(rp[1]) == {0, 2} and not set(rp[2]) & {0, 1}                           # only eligible coins


# ---------------------------------------------------------------- verdicts
def test_planted_edge_is_replicated():
    panel, funding = synth(seed=7, edge=0.03)
    h = ev(panel, funding)["summary"]["hypotheses"]
    assert h["H1"]["verdict"] == "REPLICATED" and h["H1"]["label"] is None and h["H1"]["t"] > 3 and h["H1"]["E5_timing"] > 0
    assert h["H1"]["estimate"] == pytest.approx(0.03 * 6 / 8, abs=0.008)              # excess over the 8-coin mean
    assert h["H2"]["verdict"] in ("SUPPORTED", "FAIL") and h["H3"]["verdict"] in ("SUPPORTED", "FAIL")


def test_planted_loss_is_not_replicated_and_gates_h2_h3():
    panel, funding = synth(seed=8, edge=-0.03)
    h = ev(panel, funding)["summary"]["hypotheses"]
    assert h["H1"]["verdict"] == "NOT REPLICATED" and h["H1"]["t"] < -3
    assert all(h[k]["verdict"].startswith("DESCRIPTIVE") for k in ("H2", "H3"))


def test_no_effect_is_not_replicated_and_runs_are_reproducible(plain):
    a, b = ev(*plain)["summary"], ev(*plain)["summary"]
    assert a["hypotheses"]["H1"]["verdict"] != "REPLICATED"
    assert json.dumps(a, default=s15._json) == json.dumps(b, default=s15._json)


def test_verdict_table_reads_top_to_bottom():
    good = {"degenerate": False, "S": True, "E2": True, "E3": True, "E5": True, "estimate": 0.009, "z_vs_study015": 0.0}
    v = lambda **kw: s17.h1_verdict(good | kw)
    assert v() == ("REPLICATED", None)
    assert v(z_vs_study015=-2.0) == ("REPLICATED", "smaller than in study 015")
    assert v(E5=False) == ("INCONCLUSIVE", None) and v(S=False, estimate=0.004, z_vs_study015=-1.0)[0] == "INCONCLUSIVE"
    assert v(S=False, estimate=0.001, z_vs_study015=-1.7)[0] == "NOT REPLICATED"
    assert v(S=False, estimate=-0.001, z_vs_study015=-1.0)[0] == "NOT REPLICATED"
    assert v(E2=False, z_vs_study015=-1.7)[0] == "NOT REPLICATED"
    assert v(degenerate=True)[0] == "DEGENERATE"


def test_static_picks_are_degenerate():
    panel, funding = synth(seed=9)
    fixed = {a: (t, np.full(len(t), (j + 1) * 1e-5)) for j, (a, (t, _)) in enumerate(funding.items())}
    h = ev(panel, fixed, n_random=3)["summary"]["hypotheses"]
    assert h["H1"]["change_share"] == 0 and h["H1"]["change_steps"] == 92 and h["H1"]["verdict"] == "DEGENERATE"


# ---------------------------------------------------------------- GUARDIAN path, overlap check, run-once guard
def test_guardian_backtest_per_segment(cfg):
    panel, funding = synth(n_weeks=16, seed=10)
    segs = short_segments()
    r = s17.evaluate(cut(panel, segs), funding, segments=segs, n_random=3, cfg=cfg, block_edges=(4, 8), min_weeks=10)["summary"]
    for name, weeks in (("A", 8), ("B", 4)):
        g = r["guardian_backtest"][name]
        assert g["settings"]["max_positions"] == cfg.execution.max_positions
        for h, k in (("H1", 2), ("H3", 4)):
            assert g[h]["candidates"] == weeks * k and g[h]["trades"] == g[h]["accepted"] <= g[h]["candidates"]
        assert g["H1"]["accepted"] == weeks * 2 and not g["H1"]["rejections"]         # week 1 of B is not refused as stale


def test_overlap_check_stops_on_any_difference():
    lo, hi = s17.OVERLAP_MS
    t = np.arange(lo - DAY_MS, hi + DAY_MS, 8 * 3_600_000, dtype="int64")
    r = np.linspace(0, 1e-4, len(t))
    old = {"BTC": (t[t < hi], r[t < hi])}
    assert s17.check_overlap({"BTC": (t[t >= lo], r[t >= lo])}, old) == {"BTC": int(((t >= lo) & (t < hi)).sum())}
    changed = r.copy(); changed[100] += 1e-12
    for bad in ({"BTC": (t, changed)}, {"BTC": (np.delete(t, 100), np.delete(r, 100))}, {}):
        with pytest.raises(SystemExit, match="overlap differs"):
            s17.check_overlap(bad, old)


def test_run_refuses_a_second_run(tmp_path, monkeypatch):
    (tmp_path / "summary.json").write_text("{}")
    monkeypatch.setattr(s17, "OUT", tmp_path)
    monkeypatch.setattr(s17, "load_funding", lambda *a: pytest.fail("data was read"))
    with pytest.raises(SystemExit, match="once only"):
        s17.run()


def test_run_end_to_end_on_synthetic_files(tmp_path, monkeypatch):
    """The whole command on synthetic inputs: ranges asked for, overlap check, files written, second run refused."""
    panel, funding = synth(seed=11)
    asked = []

    def fake_panel(c):
        asked.append((c.data.dataset, c.data.start_date, c.data.end_date))
        return replace(panel, kind="HISTORICAL")
    monkeypatch.setattr(s17, "OUT", tmp_path / "study_017")
    monkeypatch.setattr(s17, "N_RANDOM", 5)
    monkeypatch.setattr(s17, "load_panel", fake_panel)
    monkeypatch.setattr(s17, "load_funding", lambda name, assets: funding)
    monkeypatch.setattr(s17, "funding_fingerprint", lambda name: "synthetic")
    s17.run()
    assert asked == [(s.dataset, s.lo, s.hi) for s in s17.SEGMENTS]
    out = json.loads((tmp_path / "study_017" / "summary.json").read_text())
    assert out["weeks"] == 94 and out["seed"] == 17 and out["side_cost_bps"] == 13.0 and set(out["guardian_backtest"]) == {"A", "B"}
    assert out["segments"][0]["panel_last_bar"] == "2026-04-27 00:55:00" and out["segments"][1]["last_week_ends"] == "2026-12-07 00:00:00"
    assert out["descriptive"]["pooled_2021_2026"]["weeks"] == 193 + 94
    assert len(pd.read_csv(tmp_path / "study_017" / "weekly.csv")) == 94
    with pytest.raises(SystemExit, match="once only"):
        s17.run()
