"""Study 018 runner and page-view fetcher (reports/study_018_protocol.md): constants, allowlist, causality, left-out weeks,
hand-checked ATT and G, planted effects, false-positive rate, run-once guards. Synthetic data only: written before any
page-view data was downloaded into the project."""
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from cit import pageviews as pv
from cit import study015 as s15
from cit import study017 as s17
from cit import study018 as s18
from cit.data.store import KIND_SYNTHETIC, Panel
from cit.live import feeds
from cit.splits import make_splits

ASSETS = ["BTC", "ETH", "SOL", "DOGE", "ADA"]
A, STEP, DAY_MS, WEEK_MS = len(ASSETS), 300_000, s15.DAY_MS, s15.WEEK_MS
M0 = s18.SEGMENTS[0].first_ms                        # Monday 2022-06-27
SIDE = 13e-4


def _d(ms):
    return pd.Timestamp(int(ms), unit="ms")


def naive_att(day_views: dict, monday_ms: int) -> float:
    """ATT from calendar dates, written without the runner's code."""
    mon = _d(monday_ms)
    v = [day_views.get((mon - pd.Timedelta(days=k)).date()) for k in range(3, 38)]        # Friday back 35 days
    return float("nan") if None in v else float(np.log(sum(v[:7])) - np.log(sum(v[7:]) / 4))


def make_views(first_ms, n_days, seed, sd=0.35):
    """Daily views with a weekly shock, so that ATT changes sign and ranking often."""
    rng = np.random.default_rng(seed)
    day = first_ms + DAY_MS * np.arange(n_days, dtype="int64")
    shock = rng.normal(0, sd, (n_days // 7 + 2, A))
    v = np.round(5000 * np.exp(shock[np.arange(n_days) // 7] + rng.normal(0, 0.05, (n_days, A))))
    return {a: (day, v[:, j]) for j, a in enumerate(ASSETS)}


def synth(n_weeks=233, seed=0, b=0.0, xs=0.0, noise=0.05, m0=M0):
    """Continuous 5m panel from m0 - 8 d and daily views from 10 weeks earlier.
    b: BTC's log return per unit-sd of ATT; xs: added to the 2 coins with the highest ATT."""
    rng = np.random.default_rng(seed)
    views = make_views(m0 - 10 * WEEK_MS - 2 * DAY_MS, (n_weeks + 11) * 7, seed + 1000)
    att = np.column_stack([[naive_att({_d(t).date(): x for t, x in zip(*views[a])}, m0 + w * WEEK_MS) for w in range(n_weeks)]
                           for a in ASSETS])
    r = rng.normal(0, noise, (n_weeks + 2, A))
    r[1:n_weeks + 1, 0] += b * att[:, 0] / att[:, 0].std(ddof=1)
    for w in range(n_weeks):
        r[w + 1, np.argsort(-att[w], kind="stable")[:2]] += xs
    ts = m0 - 8 * DAY_MS + STEP * np.arange((8 + 7 * n_weeks + 3) * 288, dtype="int64")
    wk = (ts - m0 - STEP) // WEEK_MS                              # a week runs from Monday 00:05 to Monday 00:05
    bar = r[np.clip(wk + 1, 0, n_weeks + 1)] / 2016
    logo = np.log(100.0) + np.vstack([np.zeros((1, A)), np.cumsum(bar, axis=0)[:-1]])
    o, c = np.exp(logo), np.exp(logo + bar)
    panel = Panel(ts=ts, assets=list(ASSETS), open=o, high=np.maximum(o, c) * 1.00001, low=np.minimum(o, c) * 0.99999,
                  close=c, volume=np.full_like(o, 1000.0), quote_volume=np.full_like(o, 1e9), kind=KIND_SYNTHETIC,
                  source="test", step_ms=STEP, reports={})
    return panel, views


def cut(panel, segments=s18.SEGMENTS):
    return [s17.cut_panel(panel, s) for s in segments]


def ev(panel, views, **kw):
    return s18.evaluate(cut(panel), views, **({"n_random": 10, "guardian": False} | kw))


def same(a, b):
    assert json.dumps(a["summary"], default=s15._json) == json.dumps(b["summary"], default=s15._json)
    pd.testing.assert_frame_equal(a["weekly"], b["weekly"])


@pytest.fixture(scope="module")
def plain():
    return synth(seed=1)


@pytest.fixture(scope="module")
def plain_result(plain):
    return ev(*plain)


# ---------------------------------------------------------------- constants, cuts, left-out weeks
def test_constants_match_protocol(cfg):
    a, b, c = s18.SEGMENTS
    T = pd.Timestamp
    assert [(_d(s.first_ms), s.weeks, s.dataset) for s in (a, b, c, s18.THESIS)] == [
        (T("2022-06-27"), 116, "history_2020"), (T("2024-09-23"), 83, "history_2y"),
        (T("2026-09-21"), 11, "forward_2026q4"), (T("2020-09-21"), 92, "history_2020")]
    assert all(_d(s.first_ms).day_name() == "Monday" for s in (a, b, c, s18.THESIS))
    last = [_d(s.first_ms + (s.weeks - 1) * WEEK_MS) for s in (a, b, c, s18.THESIS)]
    assert last == [T("2024-09-09"), T("2026-04-20"), T("2026-11-30"), T("2022-06-20")]
    assert sum(s.weeks for s in (a, b, c)) == 210 and (c.first_ms - b.first_ms) // WEEK_MS - b.weeks == 21
    assert [(s.lo, s.hi) for s in (a, b, c, s18.THESIS)] == [
        ("2022-06-19 23:00", "2024-09-17 00:10"), ("2024-09-20 00:00", "2026-04-27 01:00"),
        ("2026-09-20 23:00", "2026-12-08 00:10"), ("2020-09-20 00:00", "2022-06-28 00:10")]
    assert s18.ASSETS == ASSETS and (s18.SEED, s18.N_RANDOM, s18.NW_LAGS, s18.PAIR) == (18, 1000, 4, 2)
    assert (s18.CUTOFF_DAYS, s18.V_DAYS, s18.BASE_WEEKS, s18.PUBLISHED) == (3, 7, 4, 0.0184)
    assert (s18.MIN_WEEKS, s18.SHARE_LO, s18.SHARE_HI, s18.DEGEN_CHANGE) == (170, 0.15, 0.85, 0.10)
    assert (s18.BLOCK_EDGES, s18.Z_CRIT, s18.ALPHA) == ((70, 140), 1.645, 0.05)
    test = make_splits(210_240, cfg.splits)["test"]                                    # history_2y: 210,240 bars
    assert T("2024-09-20") + pd.Timedelta(minutes=5 * test.start) == T(b.hi)


def test_left_out_weeks_cannot_change_any_result(plain, plain_result):
    panel, views = plain
    T = s17._ms
    gone = (((panel.ts > T("2024-09-16 00:05")) & (panel.ts < T("2024-09-20 00:00")))
            | ((panel.ts > T("2026-04-27 00:05")) & (panel.ts < T("2026-09-20 23:00"))) | (panel.ts > T("2026-12-07 00:05")))
    f = np.exp(np.random.default_rng(3).normal(0, 0.5, (gone.sum(), A)))
    bad = {k: getattr(panel, k).copy() for k in ("open", "high", "low", "close")}
    for k in bad:
        bad[k][gone] *= f
    same(plain_result, ev(replace(panel, **bad), views))
    s = plain_result["summary"]
    assert s["weeks"] == 210 and s["missing"]["outcomes"] == 0 and s["missing"]["att"] == 0
    assert s["hypotheses"]["H2"]["change_steps"] == 207 and s["descriptive"]["H1_with_previous_week_return"]["n_weeks"] == 208


# ---------------------------------------------------------------- signal
def test_causality_signals_ignore_later_prices_and_views_after_friday(plain, plain_result):
    panel, views = plain
    w, n_a = 150, 116
    t = s18.SEGMENTS[1].first_ms + (w - n_a) * WEEK_MS                                 # decision 150 lies in segment B
    rng = np.random.default_rng(4)
    late = panel.ts > t
    noisy = {k: np.where(late[:, None], getattr(panel, k) * np.exp(rng.normal(0, 0.3, panel.open.shape)), getattr(panel, k))
             for k in ("open", "high", "low", "close")}
    cutoff = t - 3 * DAY_MS                                                            # start of the last Friday used
    v2 = {a: (d, np.where(d > cutoff, v * rng.uniform(0.01, 100, len(v)), v)) for a, (d, v) in views.items()}
    cols = [f"ATT_{a}" for a in ASSETS] + ["H1_in_btc", "H2_coins", "btc_prev_week"]
    a, b = plain_result["weekly"][cols], ev(replace(panel, **noisy), v2)["weekly"][cols]
    pd.testing.assert_frame_equal(a.iloc[:w + 1], b.iloc[:w + 1])
    assert not a.iloc[w + 1:].equals(b.iloc[w + 1:])
    v3 = {a: (d, np.where(d == cutoff, v * 3, v)) for a, (d, v) in views.items()}      # Friday itself is used
    assert ev(panel, v3)["weekly"]["ATT_BTC"].iloc[w] > a["ATT_BTC"].iloc[w]


def test_att_by_hand():
    m = M0
    day = m - DAY_MS * np.arange(40, 0, -1, dtype="int64")                             # 40 days up to Sunday
    v = np.where(day >= m - 2 * DAY_MS, 1e9, np.where(day >= m - 9 * DAY_MS, 300.0, 100.0))
    v[day < m - 37 * DAY_MS] = 1e9                                                     # weekend after and days before: unused
    got = s18.att_at({"BTC": (day, v), "ETH": (np.delete(day, 10), np.delete(v, 10)), "SOL": (day[6:], v[6:])},
                     ["BTC", "ETH", "SOL"], np.array([m]))
    assert got[0, 0] == pytest.approx(np.log(3.0))
    assert np.isnan(got[0, 1]) and np.isnan(got[0, 2])                                 # one missing day, history too short
    assert s18.att_at({"BTC": (day[3:], v[3:])}, ["BTC"], np.array([m]))[0, 0] == pytest.approx(np.log(3.0))     # exactly 35


def test_signals_match_an_independent_calculation(plain, plain_result):
    _, views = plain
    wk = plain_result["weekly"]
    table = {a: {_d(t).date(): x for t, x in zip(*views[a])} for a in ASSETS}
    for w in (0, 57, 115, 116, 198, 199, 209):
        att = [naive_att(table[a], wk["decision"][w].value // 10**6) for a in ASSETS]
        np.testing.assert_allclose(wk.loc[w, [f"ATT_{a}" for a in ASSETS]].astype(float), att, atol=1e-12)
        assert wk["H1_in_btc"][w] == (att[0] > 0)
        assert set(wk["H2_coins"][w].split("+")) == {ASSETS[j] for j in np.argsort(att)[-2:]}


def test_bot_weeks_by_hand():
    """Input days run from Monday - 37 to Monday - 3."""
    want = {"2025-03-17": False, "2025-03-24": True, "2025-04-21": True, "2025-04-28": False,      # 2025-03-20 in or out
            "2025-11-03": False, "2025-11-10": True, "2026-01-05": True, "2026-01-12": False}      # 2025-11-01 .. 12-01
    assert list(s18.bot_weeks(np.array([s17._ms(m) for m in want]))) == list(want.values())


def test_previous_week_return_needs_seven_earlier_days(plain, plain_result):
    panel, _ = plain
    wk = plain_result["weekly"]
    assert list(np.nonzero(wk["btc_prev_week"].isna())[0]) == [116, 199]                # first week of B and of C
    i = int(np.searchsorted(panel.ts, M0 + 5 * WEEK_MS))
    assert wk["btc_prev_week"][5] == pytest.approx(np.log(panel.close[i, 0] / panel.close[i - 2016, 0]))


# ---------------------------------------------------------------- G, costs, random sequences
def test_gain_by_hand():
    y = np.log(1 + np.array([0.10, -0.05, 0.02, 0.04]))
    att = np.array([1.0, -1.0, 1.0, np.nan])                                           # in, out, in, no ATT
    tm = s18.timing(y, att, np.zeros(4, int), 0.0)
    assert list(tm["pos"]) == [True, False, True, False] and list(tm["ok"]) == [True, True, True, False]
    G = s18.gain(tm["r_net"], tm["pos"], tm["r"], tm["ok"])
    assert G == pytest.approx((0.10 + 0 + 0.02) / 3 - (2 / 3) * (0.10 - 0.05 + 0.02) / 3)
    c = s18.timing(y, att, np.zeros(4, int), SIDE)["r_net"]                            # enter, exit, enter, exit
    np.testing.assert_allclose(c, [1.10 * (1 - SIDE) - 1, -SIDE, 1.02 * (1 - SIDE) - 1, -SIDE], atol=1e-15)


def test_always_in_btc_gains_only_its_costs():
    y = np.random.default_rng(0).normal(0.01, 0.05, 50)
    tm = s18.timing(y, np.ones(50), np.repeat([0, 1], 25), SIDE)
    G = s18.gain(tm["r_net"], tm["pos"], tm["r"], tm["ok"])
    assert -4 * SIDE * 1.2 / 50 < G < 0                                                # 2 entries and 2 exits


def test_shifted_sequences_keep_the_number_of_weeks_in_btc():
    rng = np.random.default_rng(2)
    y, pos = rng.normal(0, 0.05, 60), rng.random(60) < 0.4
    r, ok, seg = np.exp(y) - 1, np.ones(60, bool), np.repeat([0, 1], 30)
    g = s18.shifted_gains(pos, y, r, ok, seg, 0.0, 200, 18)
    want = [(np.roll(pos, k) * r).mean() - pos.mean() * r.mean() for k in range(1, 60)]
    assert len(g) == 200 and all(np.isclose(want, v, atol=1e-12).any() for v in g)


# ---------------------------------------------------------------- statistics and verdicts
def test_statistics_match_study_code(plain_result):
    wk, h = plain_result["weekly"], plain_result["summary"]["hypotheses"]
    z = (wk["ATT_BTC"] / wk["ATT_BTC"].std()).to_numpy()
    b, se = s15.nw_ols(wk["y_BTC"].to_numpy(), np.column_stack([np.ones(210), z]), 4)
    assert (h["H1"]["estimate"], h["H1"]["se"]) == (pytest.approx(b[1]), pytest.approx(se[1]))
    Y = wk[[f"y_{a}" for a in ASSETS]]
    held = np.array([[a in c.split("+") for a in ASSETS] for c in wk["H2_coins"]])
    x = Y.to_numpy()[held].reshape(210, 2).mean(axis=1) - Y.mean(axis=1).to_numpy()
    assert h["H2"]["estimate"] == pytest.approx(x.mean()) and h["H2"]["n_weeks"] == 210


def test_planted_effects_are_supported():
    r = ev(*synth(seed=7, b=0.025, xs=0.025))["summary"]
    h1, h2 = r["hypotheses"]["H1"], r["hypotheses"]["H2"]
    assert h1["verdict"] == "SUPPORTED" and h1["label"] is None and h1["G"] > 0 and h1["t"] > 3
    assert h2["verdict"] == "SUPPORTED" and h2["estimate"] == pytest.approx(0.025 * 3 / 5, abs=0.008)
    assert r["descriptive"]["H1_percentile_of_shifts"] > 80 and r["descriptive"]["H2_percentile_of_random_pairs"] > 80


def test_planted_opposite_effects_fail():
    h = ev(*synth(seed=8, b=-0.025, xs=-0.025))["summary"]["hypotheses"]
    assert (h["H1"]["verdict"], h["H1"]["label"]) == ("FAIL", "published effect ruled out") and h["H1"]["t"] < -3
    assert h["H2"]["verdict"] == "FAIL" and h["H2"]["t"] < -3


def test_no_effect_passes_about_as_often_as_it_should():
    """Significance alone (each hypothesis at 5 %) and the whole verdict, on 300 studies without any effect."""
    rng = np.random.default_rng(5)
    seg_of, n, hits, supported = np.repeat([0, 1, 2], [116, 83, 11]), 300, np.zeros(2), 0
    for _ in range(n):
        lv = rng.normal(0, 0.3, (214, A))
        att = lv[4:] - np.log(sum(np.exp(lv[k:210 + k]) for k in range(4)) / 4)
        r = s18.score(rng.normal(0, 0.08, (210, 1)) + rng.normal(0, 0.05, (210, A)), att, seg_of, SIDE)
        hits += [r[h]["p_one_sided"] < 0.05 for h in s18.HYP]
        supported += any(r[h]["verdict"] == "SUPPORTED" for h in s18.HYP)
    assert (hits / n > 0.02).all() and (hits / n < 0.09).all() and supported / n < 0.08


def test_verdict_rules():
    good = {"degenerate": False, "S": True, "E2": True, "E3": True, "z_vs_published": 0.0}
    v = lambda **kw: s18.h1_verdict(good | kw)
    assert v() == ("SUPPORTED", None) and v(z_vs_published=-3) == ("SUPPORTED", None)
    for k in ("S", "E2", "E3"):
        assert v(**{k: False}) == ("FAIL", "not settled")
        assert v(**{k: False}, z_vs_published=-1.7) == ("FAIL", "published effect ruled out")
    assert v(degenerate=True) == ("DEGENERATE", None)
    h2 = good | {"E5": True}
    assert s18.h2_verdict(h2) == "SUPPORTED" and s18.h2_verdict(h2 | {"degenerate": True}) == "DEGENERATE"
    assert all(s18.h2_verdict(h2 | {k: False}) == "FAIL" for k in ("S", "E2", "E3", "E5"))


def test_holm_and_degenerate_rules():
    rng = np.random.default_rng(6)
    Y, seg = rng.normal(0, 0.05, (210, A)), np.zeros(210, int)
    att = rng.normal(0, 0.3, (210, A))
    up = att.copy(); up[:, 0] = np.abs(up[:, 0])                                       # always in BTC
    r = s18.score(Y, up, seg, SIDE)
    assert r["H1"]["verdict"] == "DEGENERATE" and not r["H1"]["S"] and r["H2"]["verdict"] != "DEGENERATE"
    still = np.tile([3.0, 2.0, 1.0, 0.0, -1.0], (210, 1))
    assert s18.score(Y, still, seg, SIDE)["H2"]["verdict"] == "DEGENERATE"
    few = att.copy(); few[:41] = np.nan
    r = s18.score(Y, few, seg, SIDE)
    assert r["H1"]["n_weeks"] == r["H2"]["n_weeks"] == 169 and {r[h]["verdict"] for h in s18.HYP} == {"DEGENERATE"}
    # a degenerate H1 leaves H2 alone at 5 %: p between 0.025 and 0.05 is then significant
    top2 = np.argsort(np.argsort(-up, axis=1), axis=1) < 2
    ps = [(s18.score(Y + e * top2, up, seg, SIDE)["H2"], e) for e in np.arange(0, 0.02, 0.0005)]
    mid = [h for h, _ in ps if 0.027 < h["p_one_sided"] < 0.048]
    assert mid and all(h["S"] for h in mid)
    # p = 0.03 alone is significant at 5 %, but not as the smaller of two (0.025)
    assert s18.holm({"H1": 0.03, "H2": 0.5}, 0.05)["H1"] is False and s18.holm({"H1": 0.03}, 0.05)["H1"] is True


def test_blocks_are_weeks_1_70_141(plain_result):
    wk, h = plain_result["weekly"], plain_result["summary"]["hypotheses"]
    for i, (a, b) in enumerate(((0, 70), (70, 140), (140, 210))):
        s, r = wk.iloc[a:b], np.exp(wk["y_BTC"].iloc[a:b]) - 1
        assert h["H1"]["E3_by_block"][i] == pytest.approx(s["H1_r_net"].mean() - s["H1_in_btc"].mean() * r.mean())
        assert h["H2"]["E3_by_block"][i] == pytest.approx(s["H2_d"].mean())


def test_runs_are_reproducible(plain, plain_result):
    same(plain_result, ev(*plain))


# ---------------------------------------------------------------- page views: allowlist, fetch, load
def test_allowlist_takes_only_the_page_view_path(monkeypatch):
    monkeypatch.setattr(feeds, "_sess", lambda: pytest.fail("a refused request was sent"))
    base = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user"
    for article in pv.ARTICLES.values():
        feeds._check(pv.URL.format(article, "20200801", "20261129"), None)
    for url in (f"{base}/Bitcoin/daily/20200801/20261129/x", f"{base}/../Bitcoin/daily/20200801/20261129",
                f"{base}/a%2F..%2Fb/daily/20200801/20261129", f"{base}/Bitcoin/hourly/20200801/20261129",
                f"{base}/Bitcoin/daily/20200801/20261129".replace("https", "http"),
                f"{base}/Bitcoin/daily/20200801/20261129".replace("wikimedia.org", "wikimedia.org.evil.com"),
                f"{base}/Bitcoin/daily/20200801/20261129".replace("wikimedia.org", "x@wikimedia.org"),
                "https://wikimedia.org/w/api.php", "https://wikimedia.org/api/v3/klines",
                "https://api.binance.com" + base.removeprefix("https://wikimedia.org") + "/Bitcoin/daily/20200801/20261129",
                "https://api.binance.com/api/v3/order"):
        with pytest.raises(feeds.FeedError, match="non-allowlisted"):
            feeds.public_get(url)


def api(days, **change):
    def get(url, timeout):
        article = url.split("/user/")[1].split("/")[0]
        return {"items": [{"project": "en.wikipedia", "article": article, "granularity": "daily", "access": "all-access",
                           "agent": "user", "timestamp": f"{d:%Y%m%d}00", "views": 100 + i} | change
                          for i, d in enumerate(days)]}
    return get


def test_fetch_is_once_only_and_keeps_missing_days_missing(tmp_path):
    days = [d for d in pd.date_range("2024-01-01", "2024-01-10") if d.day != 5]
    urls = []
    get = lambda url, timeout: urls.append(url) or api(days)(url, timeout)
    kw = {"base": tmp_path, "sleep": lambda s: None, "log": lambda m: None, "articles": {"BTC": "Bitcoin"}}
    man = pv.fetch_dataset("x", "2024-01-01", "2024-01-11", get=get, **kw)
    assert urls == [pv.URL.format("Bitcoin", "20240101", "20240110")]                  # the end day is exclusive
    assert man["assets"]["BTC"]["rows"] == 9 and man["assets"]["BTC"]["missing_days_inside"] == 1
    day, v = pv.load_views("x", ["BTC"], base=tmp_path)["BTC"]
    assert [_d(t) for t in day] == days and v[0] == 100 and len(pv.views_fingerprint("x", base=tmp_path)) == 16
    with pytest.raises(SystemExit, match="fetched once"):
        pv.fetch_dataset("x", "2024-01-01", "2024-01-11", get=lambda *a, **k: pytest.fail("asked again"), **kw)
    f = tmp_path / "x" / "BTC.parquet"
    pd.read_parquet(f).assign(views=1).to_parquet(f, index=False)
    with pytest.raises(ValueError, match="manifest"):
        pv.load_views("x", ["BTC"], base=tmp_path)


def test_fetch_refuses_wrong_rows_and_waits_when_rate_limited():
    days, lo, hi = pd.date_range("2024-01-01", "2024-01-03"), s17._ms("2024-01-01"), s17._ms("2024-01-04")
    for bad in ({"agent": "all-agents"}, {"article": "Other"}, {"timestamp": "2024010100"}, {"timestamp": "2023123100"}):
        with pytest.raises(ValueError):
            pv.fetch_views("Bitcoin", lo, hi, get=api(days, **bad))
    waits, left = [], [2]

    def limited(url, timeout):
        left[0] -= 1
        if left[0] >= 0:
            raise feeds.FeedError("wikimedia.org: HTTP 429 slow down")
        return api(days)(url, timeout)
    assert len(pv.fetch_views("Bitcoin", lo, hi, get=limited, sleep=waits.append)) == 3 and waits == [60.0, 60.0]

    def broken(url, timeout):
        raise feeds.FeedError("wikimedia.org: HTTP 404")
    with pytest.raises(feeds.FeedError, match="404"):
        pv.fetch_views("Bitcoin", lo, hi, get=broken, sleep=lambda s: pytest.fail("waited"))


# ---------------------------------------------------------------- GUARDIAN path and run-once guard
def test_guardian_backtest(cfg):
    panel, views = synth(n_weeks=14, seed=10)
    iso = lambda ms: _d(ms).strftime("%Y-%m-%d %H:%M")
    segs = (s17.Segment("A", "x", M0, 8, iso(M0 - 8 * DAY_MS), iso(M0 + 8 * WEEK_MS + 12 * STEP)),)
    r = s18.evaluate(cut(panel, segs), views, segments=segs, n_random=3, cfg=cfg, block_edges=(3, 6), min_weeks=5)
    g, n_btc = r["summary"]["guardian_backtest"]["A"], int(r["weekly"]["H1_in_btc"].sum())
    assert 0 < n_btc < 8 and g["H1"]["candidates"] == n_btc and g["H2"]["candidates"] == 16
    assert g["H1"]["accepted"] == n_btc and g["H2"]["accepted"] == 16 and not g["H2"]["rejections"]
    assert g["settings"]["max_positions"] == cfg.execution.max_positions


def test_run_refuses_a_second_run(tmp_path, monkeypatch):
    (tmp_path / "summary.json").write_text("{}")
    monkeypatch.setattr(s18, "OUT", tmp_path)
    monkeypatch.setattr(s18, "load_views", lambda *a: pytest.fail("data was read"))
    with pytest.raises(SystemExit, match="once only"):
        s18.run()


def test_run_end_to_end_on_synthetic_files(tmp_path, monkeypatch):
    """The whole command on synthetic inputs: ranges and coins asked for, files written, second run refused."""
    first = s18.THESIS.first_ms
    panel, views = synth(n_weeks=326, seed=11, m0=first)
    asked = []

    def fake_panel(c):
        asked.append((c.data.dataset, c.data.start_date, c.data.end_date, tuple(c.data.assets)))
        return replace(panel, kind="HISTORICAL")
    monkeypatch.setattr(s18, "OUT", tmp_path / "study_018")
    monkeypatch.setattr(s18, "N_RANDOM", 5)
    monkeypatch.setattr(s18, "load_panel", fake_panel)
    monkeypatch.setattr(s18, "load_views", lambda name, assets: views)
    monkeypatch.setattr(s18, "views_fingerprint", lambda name: "synthetic")
    s18.run()
    assert asked == [(s.dataset, s.lo, s.hi, tuple(ASSETS)) for s in (*s18.SEGMENTS, s18.THESIS)]
    out = json.loads((tmp_path / "study_018" / "summary.json").read_text())
    assert out["weeks"] == 210 and out["seed"] == 18 and out["n_random"] == 5 and out["side_cost_bps"] == 13.0
    assert [s["panel_last_bar"] for s in out["segments"]] == ["2024-09-17 00:05:00", "2026-04-27 00:55:00", "2026-12-08 00:05:00"]
    assert set(out["guardian_backtest"]) == {"A", "B", "C"} and out["descriptive"]["thesis_period"]["BTC"]["n_weeks"] == 92
    assert len(pd.read_csv(tmp_path / "study_018" / "weekly.csv")) == 210
    with pytest.raises(SystemExit, match="once only"):
        s18.run()
