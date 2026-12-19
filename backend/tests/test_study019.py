"""Study 019 runner (reports/study_019_protocol.md): constants, causality, series breaks, hand-checked returns and costs,
planted effects, false-positive rate, agreement with an independent implementation, run-once guard. Synthetic data only:
written before any price file was downloaded into the project."""
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from cit import study015 as s15
from cit import study019 as s19
from cit.archive import Daily
from study019_reference import reference

DAY_MS, WEEK_MS = s15.DAY_MS, s15.WEEK_MS
D0 = pd.Timestamp("2020-01-01")
T = pd.Timestamp


def ms(x) -> int:
    return int(T(x).value // 1_000_000)


def idx(x) -> int:
    return (T(x) - D0).days


def synth(n_weeks=334, A=30, seed=0, edge=0.0, by="H1", only_before=None, coin_noise=0.045, drift=0.0, mkt=0.03) -> Daily:
    """Daily candles from 2020-01-01 with one market factor. edge: simple-ish extra weekly log return of the 6 coins that
    the rule `by` picks on each Monday (only_before: week number at which it stops). Built forward, one week at a time."""
    rng = np.random.default_rng(seed)
    m0 = idx("2020-07-06")
    D = m0 + 7 * n_weeks + 1
    own = coin_noise * np.linspace(0.6, 1.4, A)
    r = drift + rng.normal(0, mkt, (D, 1)) + rng.normal(0, 1, (D, A)) * own - own ** 2 / 2
    if edge:
        for w in range(n_weeks):
            t = m0 + 7 * w                                       # the Monday; signals use days before it
            s = -r[t - 21:t].sum(axis=0) if by == "H1" else r[t - 180:t].std(axis=0, ddof=1)
            if only_before is None or w < only_before:
                r[t:t + 7, np.argsort(s, kind="stable")[:6]] += edge / 7
    logc = np.log(10.0) + np.cumsum(r, axis=0)
    c, o = np.exp(logc), np.exp(logc - r)
    qv = 5e6 * np.exp(rng.normal(0, 0.3, (D, A)) + np.linspace(1.5, 0, A))
    return Daily(day=ms(D0) + DAY_MS * np.arange(D, dtype="int64"), symbols=[f"C{i:02d}USDT" for i in range(A)], open=o,
                 high=np.maximum(o, c) * 1.001, low=np.minimum(o, c) * 0.999, close=c, qv=qv)


def edit(d: Daily, **cells) -> Daily:
    """Copy of d with changes: field=[(days, coin, value or function)]. field "all" sets open, high, low, close and qv."""
    f = {k: getattr(d, k).copy() for k in ("open", "high", "low", "close", "qv")}
    for name, items in cells.items():
        for t, a, v in items:
            for k in (f if name == "all" else (name,)):
                f[k][t, a] = v(f[k][t, a]) if callable(v) else v
    return replace(d, **f)


def ev(d, n_weeks=334, **kw):
    return s19.evaluate(d, n_weeks=n_weeks, **({"n_random": 3} | kw))


def hyp(d, h, **kw):
    return ev(d, **kw)["summary"]["hypotheses"][h]


@pytest.fixture(scope="module")
def plain():
    return synth(A=40, seed=1)


@pytest.fixture(scope="module")
def plain_result(plain):
    return ev(plain)


# ---------------------------------------------------------------- constants
def test_constants_match_protocol():
    first = pd.Timestamp(s19.FIRST_MS, unit="ms")
    assert first == T("2020-07-06") and first.day_name() == "Monday" and s19.N_WEEKS == 334
    dec = pd.date_range(first, periods=334, freq="7D")
    assert dec[-1] == T("2026-11-23") and dec[99] == T("2022-05-30") and dec[100] == T("2022-06-06")
    assert dec[216] == T("2024-08-26") and dec[217] == T("2024-09-02") and s19.BLOCK_EDGES == (100, 217)
    assert (s19.N_CLOSES, s19.STRENGTH_DAYS, s19.VOLUME_DAYS) == (181, 21, 30)
    assert (s19.MIN_VOLUME, s19.MIN_VOL, s19.UNIVERSE, s19.MIN_UNIVERSE, s19.HOLD) == (1e6, 0.01, 30, 20, 6)
    assert (s19.JUMP_HI, s19.JUMP_LO, s19.HAIRCUT, s19.SIDE, s19.SIDE_HARD) == (2.0, 0.5, 0.10, 0.0020, 0.0030)
    assert (s19.MIN_WEEKS, s19.MIN_COINS, s19.MAX_UNCHANGED, s19.SMALL) == (250, 10, 0.90, 0.005)
    assert (s19.ALPHA, s19.Z_CRIT, s19.NW_LAGS, s19.SEED, s19.N_RANDOM) == (0.05, 1.645, 4, 19, 1000)


# ---------------------------------------------------------------- causality
def test_causality_later_prices_leave_signals_and_picks_unchanged(plain, plain_result):
    w = 150
    t = idx("2020-07-06") + 7 * w                                # everything from Monday's candle on is changed
    rng = np.random.default_rng(4)
    f = {k: getattr(plain, k).copy() for k in ("open", "high", "low", "close", "qv")}
    scale = np.exp(rng.normal(0, 0.5, f["open"][t:].shape))
    for k in ("open", "high", "low", "close"):
        f[k][t:] *= scale
    f["qv"][t:] *= rng.uniform(0.001, 1000, scale.shape)
    b = ev(replace(plain, **f))["weekly"]
    a, cols = plain_result["weekly"], ["qualifying", "universe", "H1_coins", "H2_coins"]
    pd.testing.assert_frame_equal(a[cols].iloc[:w + 1], b[cols].iloc[:w + 1])
    assert not a[cols].iloc[w + 1:].equals(b[cols].iloc[w + 1:])
    gone = edit(plain, all=[(slice(t, None), slice(0, 20), np.nan)])                  # half the coins vanish from Monday on
    pd.testing.assert_frame_equal(a[cols].iloc[:w + 1], ev(gone)["weekly"][cols].iloc[:w + 1])
    sunday = edit(plain, close=[(t - 1, slice(None), lambda x: x * np.exp(rng.normal(0, 0.2, x.shape)))],
                  high=[(t - 1, slice(None), lambda x: x * 10)], low=[(t - 1, slice(None), lambda x: x / 10)])
    assert ev(sunday)["weekly"]["H1_coins"].iloc[w] != a["H1_coins"].iloc[w]          # Sunday's close itself is used


# ---------------------------------------------------------------- series, signals, qualification
def test_series_breaks():
    d = synth(n_weeks=3, A=3, seed=2)
    z = 50
    d = edit(d, all=[(z, 0, np.nan)], qv=[(z, 1, 0.0)],
             **{k: [(slice(z, None), 2, lambda x: x * 2.3)] for k in ("open", "high", "low", "close")})
    s = s19.series(d)
    assert s.n[z - 1].tolist() == [z] * 3 and s.n[z].tolist() == [0, 0, 1] and s.n[z + 1].tolist() == [1, 1, 2]
    assert s.end[0].tolist() == [z - 1] * 3 and (s.end[z + 1] == len(d.day) - 1).all()
    c = s19.check_counts(d)
    assert (c["missing_days_inside"], c["zero_volume_candles"], c["jump_breaks"], c["series"]) == (1, 1, 1, 6)
    assert c["jumps"] == ["C02USDT 2020-02-20"]


@pytest.mark.parametrize("factor, breaks", [(2.0, False), (2.001, True), (0.5, False), (0.499, True)])
def test_jump_limits(factor, breaks):
    d = synth(n_weeks=2, A=1, seed=3)
    f = {k: getattr(d, k).copy() for k in ("open", "high", "low", "close")}
    f["open"][60] = f["close"][59] * factor
    f["high"][60], f["low"][60] = f["open"][60] * 3 + f["close"][60], 1e-9
    assert bool(s19.series(replace(d, **f)).n[60, 0] == 1) is breaks


def test_bad_candles_are_not_valid():
    d = synth(n_weeks=2, A=5, seed=3)
    d = edit(d, high=[(60, 0, 0.001)], low=[(60, 1, 1e9)], close=[(60, 2, -1.0)], open=[(60, 3, np.inf)])
    assert s19.series(d).valid[60].tolist() == [False, False, False, False, True]


def test_signals_by_hand_and_who_qualifies():
    d = synth(n_weeks=6, A=40, seed=5)
    t = idx("2020-07-05")
    flat = np.exp(np.cumsum(np.where(np.arange(len(d.day)) % 2, 0.002, -0.002)))      # 0.2 % a day: a pegged coin
    z = t - 179
    d = edit(d, all=[(z, 4, np.nan), (z - 2, 5, np.nan)], qv=[(slice(t - 14, t + 1), 6, 1e9), (slice(t - 29, t + 1), 7, 9.99e5)],
             open=[(slice(None), 3, np.roll(flat, 1))], high=[(slice(None), 3, 2.0)], low=[(slice(None), 3, 0.5)],
             close=[(slice(None), 3, flat)])
    s = s19.series(d)
    assert s.n[t, 4] == 179 and s.n[t, 5] == 181
    S1, S2, Q = s19.signals(d, s, t)
    med = np.median(d.qv[t - 29:t + 1], axis=0)
    ok = [a for a in range(40) if a not in (3, 4, 7)]             # pegged, too young, too little volume
    assert sorted(ok, key=lambda a: -med[a])[:30] == sorted(np.nonzero(Q)[0], key=lambda a: -med[a]) and Q.sum() == 30
    for a in (0, 5, 6):                                          # 15 days of huge volume do not move a 30-day median far
        assert Q[a] and S1[a] == pytest.approx(np.log(d.close[t, a] / d.close[t - 21, a]))
        lr = [np.log(d.close[k, a] / d.close[k - 1, a]) for k in range(t - 179, t + 1)]
        assert len(lr) == 180 and S2[a] == pytest.approx(np.std(lr, ddof=1))
    assert np.isnan(S1[~Q]).all() and np.isnan(S2[~Q]).all()


def test_reused_ticker_must_qualify_again():
    d = synth(n_weeks=40, A=30, seed=6)
    die, back = idx("2020-08-05"), idx("2020-08-19")
    d = edit(d, all=[(slice(die, back), 0, np.nan)], **{k: [(slice(back, None), 0, lambda x: x * 1e4)]
                                                          for k in ("open", "high", "low", "close")})
    wk = ev(d, n_weeks=40, block_edges=(13, 26), min_weeks=10)["weekly"]
    q = wk["universe"].str.split("+").map(lambda u: "C00USDT" in u)
    first_again = T("2020-08-19") + pd.Timedelta(days=181)       # the first Monday with 181 closes since its return
    assert (q == ((wk["decision"] < T("2020-08-05")) | (wk["decision"] >= first_again))).all() and q.iloc[-1]


# ---------------------------------------------------------------- outcomes, costs
def test_outcomes_by_hand():
    d = synth(n_weeks=4, A=6, seed=7)
    s0 = idx("2020-07-13")                                       # second decision Monday
    d = edit(d, all=[(slice(s0 + 3, None), 0, np.nan), (s0, 1, np.nan), (s0 + 7, 2, np.nan)],
             **{k: [(slice(s0 + 5, None), 3, lambda x: x / 1000)] for k in ("open", "high", "low", "close")})
    mon = s19.monday_index(d, s19.FIRST_MS, 4)
    s = s19.series(d)
    R, sold = s19.outcomes(d, s, mon)
    o, c = d.open, d.close
    assert R[1, 0] == pytest.approx(c[s0 + 2, 0] * 0.9 / o[s0, 0] - 1) and sold[1, 0]        # last close was on Wednesday
    assert np.isnan(R[1, 1]) and not sold[1, 1] and sold[0, 1]                                 # did not trade this Monday ...
    assert R[0, 1] == pytest.approx(c[s0 - 1, 1] * 0.9 / o[s0 - 7, 1] - 1)                     # ... so it left on Sunday
    assert R[1, 2] == pytest.approx(c[s0 + 6, 2] * 0.9 / o[s0, 2] - 1) and sold[1, 2]
    assert R[1, 3] == pytest.approx(c[s0 + 4, 3] * 0.9 / o[s0, 3] - 1) and sold[1, 3]          # re-issued at a new unit
    assert R[1, 4] == pytest.approx(o[s0 + 7, 4] / o[s0, 4] - 1) and not sold[1, 4]
    half, _ = s19.outcomes(d, s, mon, haircut=0.5)
    late, _ = s19.outcomes(d, s, mon, late=True)
    assert half[1, 0] == pytest.approx(c[s0 + 2, 0] * 0.5 / o[s0, 0] - 1) and half[1, 4] == R[1, 4]
    assert late[1, 4] == pytest.approx(c[s0 + 7, 4] / c[s0, 4] - 1) and late[1, 0] == pytest.approx(c[s0 + 2, 0] * 0.9 / c[s0, 0] - 1)


def test_costs_by_hand():
    W = np.array([[0.5, 0.5, 0.0], [0.0, 0.5, 0.5]])
    R, sold = np.array([[0.2, -0.4, 0.0], [np.nan, 0.1, -0.5]]), np.zeros((2, 3), bool)
    sold[1, 2] = True
    r = s19.simulate(W, R, sold, np.zeros(2, int), 0.01)
    g1 = 0.5 * 1.2 + 0.5 * 0.6                                   # 0.9: the weights drift to 2/3 and 1/3
    turn2 = 2 / 3 + (0.5 - 1 / 3) + 0.5
    end = 0.5 * 1.1 + 0.5 * 0.5                                  # 0.8, of which the coin sold mid-week is 0.25
    assert r["gross"].tolist() == pytest.approx([g1 - 1, 0.5 * 1.1 + 0.25 - 1])
    assert r["net"].tolist() == pytest.approx([g1 * 0.99 - 1, (1 - 0.01 * turn2) * (end - 0.01 * 0.25) * (1 - 0.01 * 0.55 / end) - 1])
    two = s19.simulate(W, R, sold, np.array([0, 1]), 0.01)       # separate stretches: each starts in cash, pays its exit
    assert two["net"][0] == pytest.approx(0.99 * 0.9 * 0.99 - 1) and two["turnover"][0] == pytest.approx(2.0)
    assert (s19.simulate(W, R, sold, np.zeros(2, int), 0.0)["net"] == r["gross"]).all()


def test_weeks_with_few_coins_are_cash_and_not_evaluated():
    d = synth(n_weeks=30, A=22, seed=8)
    lo, hi = idx("2020-07-06") + 7 * 10 - 20, idx("2020-07-06") + 7 * 14
    d = edit(d, qv=[(slice(lo, hi), slice(0, 5), 10.0)])
    r = ev(d, n_weeks=30, block_edges=(10, 20), min_weeks=5)
    wk = r["weekly"]
    few = wk["qualifying"] < 20
    assert 0 < few.sum() < 10 and wk.loc[few, ["basket_return", "H1_gross", "H1_net"]].isna().all().all()
    assert r["summary"]["weeks_evaluated"] == (~few).sum() == r["summary"]["hypotheses"]["H1"]["n_weeks"]
    last = int(np.nonzero(few)[0][0]) - 1                        # the last week before the gap pays for going to cash
    assert wk["H1_turnover"].iloc[last] > 1 and wk["H1_turnover"].iloc[int(np.nonzero(few)[0][-1]) + 1] > 1 - 1e-9


# ---------------------------------------------------------------- verdicts
def test_planted_edge_is_supported_and_the_opposite_fails():
    for h, seed in (("H1", 11), ("H2", 12)):
        good = hyp(synth(seed=seed, edge=0.04, by=h, drift=0.001), h)
        assert good["verdict"] == "SUPPORTED" and good["label"] is None and good["a"] == pytest.approx(0.04, abs=0.02)
        bad = hyp(synth(seed=seed, edge=-0.03, by=h, drift=0.001), h)
        assert bad["verdict"] == "FAIL" and bad["a"] < 0 and bad["label"] == "too small to matter" and not bad["S"]


def test_edge_only_in_block_1_fails_b():
    r = hyp(synth(seed=13, edge=0.07, only_before=100, drift=0.001), "H1")
    assert r["S"] and r["C"] and not r["B"] and r["verdict"] == "FAIL" and r["G_by_block"][0] > 0


def test_edge_from_one_coin_fails_k():
    rng = np.random.default_rng(14)
    W, A = 334, 30
    R = 0.02 * rng.normal(size=(W, 1)) + rng.normal(0, 0.05, (W, A))
    S1 = rng.normal(size=(W, A))
    S1[:, 3] = 9.0                                               # always picked; the only coin with an edge
    R[:, 3] += 0.10
    sold, Q = np.zeros((W, A), bool), np.ones((W, A), bool)
    r = s19.score(S1, rng.normal(size=(W, A)), Q, R, sold)["H1"]
    assert r["S"] and r["C"] and r["B"] and r["M"] and not r["K"] and r["best_coin"] == 3 and r["verdict"] == "FAIL"
    assert r["G_without_best_coin"] == pytest.approx(r["G"] - r["best_coin_adds"])


def test_beating_a_falling_basket_is_not_enough():
    r = hyp(synth(seed=15, edge=0.04, drift=-0.02), "H1")
    assert r["S"] and r["C"] and r["B"] and r["compounded_net_return"] < 0 and not r["M"] and r["verdict"] == "FAIL"


def test_degenerate_cases_are_left_out_of_holm():
    rng = np.random.default_rng(16)
    W, A = 334, 30
    R, sold, Q = rng.normal(0.002, 0.08, (W, A)), np.zeros((W, A), bool), np.ones((W, A), bool)
    fixed = np.tile(np.arange(A, dtype=float), (W, 1))           # the same 6 coins every week
    r = s19.score(fixed, fixed, Q, R, sold)
    assert r["H1"]["verdict"] == r["H2"]["verdict"] == "DEGENERATE" and r["H1"]["picks_unchanged_share"] == 1.0
    assert s19.score(fixed, rng.normal(size=(W, A)), Q, R, sold, min_weeks=335)["H2"]["verdict"] == "DEGENERATE"


def test_false_positive_rate_without_an_edge():
    """S alone is a 5 % family-wise test. With every criterion, passes must be rarer still."""
    W, A, n, s_hits, passes = 334, 30, 300, 0, 0
    sold, Q = np.zeros((W, A), bool), np.ones((W, A), bool)
    rng = np.random.default_rng(17)
    for _ in range(n):
        R = np.exp(0.06 * rng.normal(size=(W, 1)) + 0.10 * rng.standard_t(4, (W, A)) / np.sqrt(2) - 0.003) - 1
        r = s19.score(rng.normal(size=(W, A)), rng.normal(size=(W, A)), Q, R, sold)
        s_hits += r["H1"]["S"] or r["H2"]["S"]
        passes += "SUPPORTED" in (r["H1"]["verdict"], r["H2"]["verdict"])
    assert s_hits / n < 0.09 and passes <= s_hits


# ---------------------------------------------------------------- agreement with the independent implementation
def messy(seed=21, n_weeks=334) -> Daily:
    """Listings, deaths, gaps, jumps, zero volume, thin coins, a pegged coin and a spell with few coins."""
    d = synth(n_weeks=n_weeks, A=50, seed=seed, coin_noise=0.05)
    rng, D = np.random.default_rng(seed + 1), len(d.day)
    cells = []
    for a in range(50):
        if a % 3 == 0:
            cells.append((slice(0, int(rng.integers(0, D // 3))), a, np.nan))
        if a % 4 == 1:
            cells.append((slice(int(rng.integers(D // 2, D)), None), a, np.nan))
        for t in rng.integers(0, D, 2 if a % 2 else 0):
            cells.append((int(t), a, np.nan))
    d = edit(d, all=cells, qv=[(int(rng.integers(0, D)), a, 0.0) for a in range(0, 50, 7)])
    u = int(rng.integers(D // 3, D // 2))
    d = edit(d, **{k: [(slice(u, None), 8, lambda x: x * 50)] for k in ("open", "high", "low", "close")})
    few = idx("2020-07-06") + 7 * (n_weeks // 2)
    return edit(d, qv=[(slice(few, few + 60), slice(0, 35), 1000.0)])


@pytest.mark.parametrize("seed", [21, 22])
def test_agrees_with_the_independent_implementation(seed):
    d = messy(seed)
    mine, ref = ev(d), reference(d.day, d.symbols, d.open, d.high, d.low, d.close, d.qv)
    wk = mine["weekly"]
    assert mine["summary"]["weeks_evaluated"] < 334
    for i, r in enumerate(ref["weeks"]):
        row = wk.iloc[i]
        assert row["decision"] == T(r["date"]) and row["universe"] == "+".join(r["qualified"]), i
        assert bool(np.isfinite(row["basket_return"])) == r["evaluated"]
        if r["evaluated"]:
            assert row["basket_return"] == pytest.approx(r["basket"], abs=1e-12)
            for h in s19.HYP:
                assert set(row[f"{h}_coins"].split("+")) == set(r[h]["picks"]), (i, h)
                assert [row[f"{h}_gross"], row[f"{h}_net"], row[f"{h}_net_hard"]] == pytest.approx(
                    [r[h]["gross"], r[h]["net20"], r[h]["net30"]], abs=1e-12), (i, h)
    for h in s19.HYP:
        m, r = mine["summary"]["hypotheses"][h], ref[h]
        for a, b in (("a", "a"), ("b", "b"), ("se", "se"), ("t", "t"), ("p_one_sided", "p"), ("G", "G20"), ("G_at_30bp", "G30"),
                     ("G_blocks_2_3", "G_blocks_2_3"), ("best_coin_adds", "best_coin_contribution"),
                     ("compounded_net_return", "compounded_net20"), ("picks_unchanged_share", "unchanged_share"),
                     ("n_weeks", "n_weeks"), ("coins_held", "coins_held")):
            assert m[a] == pytest.approx(r[b], rel=1e-8, abs=1e-11), (h, a)
        assert m["G_by_block"] == pytest.approx(r["G_blocks"], abs=1e-11) and m["best_coin"] == r["best_coin"]
        assert all(m[c] == r[c] for c in "SCBKM") and (m["verdict"], m["label"], m["degenerate"]) == (
            r["verdict"], r["label"], r["degenerate"])


# ---------------------------------------------------------------- descriptives, data check, run once
def test_descriptives_and_reproducibility(plain, plain_result):
    s = plain_result["summary"]
    again = ev(plain)
    assert json.dumps(s, default=s15._json) == json.dumps(again["summary"], default=s15._json)
    for h in s19.HYP:
        x, r, wk = s["descriptive"][h], s["hypotheses"][h], plain_result["weekly"]
        assert x["one_day_later"]["G"] != r["G"] and x["exit_penalty_0"]["G"] == r["G"] == x["exit_penalty_50pct"]["G"]
        added = plain_result["by_coin"][f"{h}_added_per_week"]
        assert added.sum() == pytest.approx(r["a"], abs=1e-12) and added.max() == pytest.approx(r["best_coin_adds"])
        assert x["coins_that_added_most"][0]["pair"] == r["best_coin"] and len(x["coins_that_cost_most"]) == 10
        assert sum(v["weeks"] for v in x["by_year"].values()) == 334
        assert [v["weeks"] for v in x["by_block"].values()] == [100, 117, 117]
        assert [v["G"] for v in x["by_block"].values()] == r["G_by_block"]
        assert np.prod(1 + wk[f"{h}_net"]) - 1 == pytest.approx(r["compounded_net_return"])
        assert x["mean_net_return_minus_basket"] == pytest.approx((wk[f"{h}_net"] - wk["basket_return"]).mean())
        assert (x["criteria_failed"] == []) is (r["verdict"] == "SUPPORTED")
    cost = s19.break_even(*(np.array(v) for v in ([[1.0]] * 5, [[0.02], [0.01], [0.03], [0.0], [0.02]], [[False]] * 5, [0] * 5)),
                          np.array([0.02, 0.01, 0.03, 0.0, 0.02]), np.array([0.01, -0.01, 0.0, 0.01, -0.01]))
    assert 100 < cost < 1000


def test_archive_wide_gaps_are_found():
    d = synth(n_weeks=2, A=30, seed=9)
    assert s19.check_counts(d)["archive_wide_gap_days"] == []
    assert s19.check_counts(edit(d, all=[(40, slice(0, 16), np.nan)]))["archive_wide_gap_days"] == ["2020-02-10"]
    part = s19.check_counts(edit(d, all=[(40, slice(0, 9), np.nan)]))
    assert part["archive_wide_gap_days"] == [] and part["days_with_most_one_day_gaps"] == ["2020-02-10: 9 of 30 pairs"]
    assert s19.check_counts(edit(d, all=[(slice(40, 44), slice(0, 20), np.nan)]))["archive_wide_gap_days"] == ["2020-02-10"]


def test_holes_that_hit_many_pairs_stop_the_run_and_delistings_do_not():
    d = synth(n_weeks=2, A=60, seed=9)
    hole = s19.check_counts(edit(d, all=[(slice(40, 43), slice(0, 10), np.nan)]))
    assert hole["archive_wide_gap_days"] == ["2020-02-10"]
    assert hole["days_after_which_most_pairs_stop"] == ["2020-02-09: 10 pairs, 10 back within a week"]
    assert s19.check_counts(edit(d, all=[(slice(40, 43), slice(0, 9), np.nan)]))["archive_wide_gap_days"] == []
    assert s19.check_counts(edit(d, all=[(slice(40, 47), slice(0, 10), np.nan)]))["archive_wide_gap_days"] == ["2020-02-10"]
    assert s19.check_counts(edit(d, all=[(slice(40, 48), slice(0, 10), np.nan)]))["archive_wide_gap_days"] == []
    dead = s19.check_counts(edit(d, all=[(slice(40, None), slice(0, 20), np.nan)]))
    assert dead["archive_wide_gap_days"] == [] and dead["days_after_which_most_pairs_stop"] == ["2020-02-09: 20 pairs, 0 back within a week"]


def test_unit_change_inside_a_day_is_listed_and_can_be_marked(monkeypatch):
    d, t = synth(n_weeks=20, A=30, seed=18), idx("2020-08-05")
    up = lambda x: x * 1000
    d = edit(d, close=[(slice(t, None), 4, up)], high=[(slice(t, None), 4, up)], open=[(slice(t + 1, None), 4, up)],
             low=[(slice(t + 1, None), 4, up)])
    kw = {"n_weeks": 20, "block_edges": (7, 14), "min_weeks": 5}
    assert s19.check_counts(d)["days_moving_more_than_5x"] == ["C04USDT 2020-08-05"] and s19.check_counts(d)["jump_breaks"] == 0
    assert ev(d, **kw)["weekly"]["basket_return"].iloc[4] > 10                         # what an unmarked one would do
    monkeypatch.setattr(s19, "UNIT_DAYS", (("C04USDT", "2020-08-05"),))
    wk, s = ev(d, **kw)["weekly"], s19.series(d)
    assert abs(wk["basket_return"].iloc[4]) < 0.5 and "C04USDT" not in wk["universe"].iloc[5]
    assert s.end[t - 2, 4] == t - 1 and s.n[t, 4] == 0 and s.n[t + 1, 4] == 1
    assert s19.check_counts(d)["unit_change_days_set_by_hand"] == ["C04USDT 2020-08-05"]


def test_a_failed_save_does_not_use_up_the_run(tmp_path, monkeypatch):
    d, real, to_csv = synth(seed=10, A=32), s19.evaluate, pd.DataFrame.to_csv
    for k, v in (("OUT", tmp_path / "s"), ("evaluate", lambda x: real(x, n_random=2)), ("fingerprint", lambda name: "synthetic"),
                 ("load_daily", lambda name, pairs: d)):
        monkeypatch.setattr(s19, k, v)

    def full_disk(*a, **k):
        raise OSError("No space left on device")
    monkeypatch.setattr(pd.DataFrame, "to_csv", full_disk)
    with pytest.raises(OSError):
        s19.run()
    assert not (tmp_path / "s" / "summary.json").exists()
    monkeypatch.setattr(pd.DataFrame, "to_csv", to_csv)
    s19.run()
    assert sorted(f.name for f in (tmp_path / "s").iterdir()) == ["by_coin.csv", "summary.json", "weekly.csv"]


def test_run_is_once_only_and_stops_on_archive_gaps(tmp_path, monkeypatch):
    d = synth(seed=10, A=32)
    monkeypatch.setattr(s19, "OUT", tmp_path / "study_019")
    real = s19.evaluate
    monkeypatch.setattr(s19, "evaluate", lambda x: real(x, n_random=3))
    monkeypatch.setattr(s19, "fingerprint", lambda name: "synthetic")
    asked = []
    monkeypatch.setattr(s19, "load_daily", lambda name, pairs: asked.append((name, pairs.name)) or edit(d, all=[(90, slice(0, 30), np.nan)]))
    with pytest.raises(SystemExit, match="archive-wide gaps"):
        s19.run()
    assert not (tmp_path / "study_019").exists()
    monkeypatch.setattr(s19, "load_daily", lambda name, pairs: asked.append((name, pairs.name)) or d)
    s19.run()
    assert set(asked) == {("wide_2020", "study_019_pairs.csv")}
    out = json.loads((tmp_path / "study_019" / "summary.json").read_text())
    assert out["weeks"] == 334 and out["seed"] == 19 and out["side_cost_bps"] == [20.0, 30.0]
    assert len(pd.read_csv(tmp_path / "study_019" / "weekly.csv")) == 334 and (tmp_path / "study_019" / "by_coin.csv").exists()
    monkeypatch.setattr(s19, "load_daily", lambda *a: pytest.fail("data was read"))
    with pytest.raises(SystemExit, match="once only"):
        s19.run()
