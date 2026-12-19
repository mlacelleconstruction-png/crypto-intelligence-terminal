"""Study 020 (reports/study_020_protocol.md): constants, causality, hand-checked bookkeeping, liquidation, missing data, agreement with
the second version, planted and absent effects, verdicts, downloader, run-once guard. Made-up data only: written before any perpetual
price was downloaded."""
import hashlib
import io
import json
import re
import zipfile
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from cit import perp as pf
from cit import study020 as s20
from cit.live import feeds
from study020_reference import reference

H, D, W = s20.HOUR_MS, s20.DAY_MS, s20.WEEK_MS
M0 = s20._ms("2021-01-04")
COINS = list("ABCDEFGH")
PRICES = ["open", "high", "low", "close"]


def world(weeks=30, seed=0, level=0.2, first=M0, sd=0.01, jumps=0, gaps=0, basis=0.001, wander=0.0):
    """Raw inputs as the runner gets them. level: yearly funding (one number or one per coin); wander: how much it drifts."""
    rng = np.random.default_rng(seed)
    hours = first + H * np.arange(168 * weeks + 1, dtype="int64")
    spot, perp, funding = {}, {}, {}
    for k, c in enumerate(COINS):
        r = rng.normal(0, sd, len(hours))
        for j in rng.integers(1, len(hours), jumps):
            r[j] += rng.choice([-0.35, 0.3, 0.75])
        s = 10 * np.exp(np.cumsum(r))
        o = s * (1 + rng.normal(0, basis, len(hours)))
        cl = np.append(o[1:], o[-1])
        px = pd.DataFrame({"open": o, "high": np.maximum(o, cl) * (1 + abs(rng.normal(0, 0.003, len(hours)))),
                           "low": np.minimum(o, cl) * 0.998, "close": cl, "qv": 1e6}, index=hours)
        gone = rng.integers(0, len(hours), gaps)
        gone = np.unique(gone[gone % 168 != 0])                            # never a Monday 00:00
        s[gone[gone % 2 == 0]] = np.nan
        t = np.arange(first - 29 * D, hours[-1] + 1, 8 * H, dtype="int64")
        lv = level[k] if np.ndim(level) else level
        f = (lv + wander * np.cumsum(rng.normal(0, 1, len(t))) / 30) / 1095 + rng.normal(0, 2e-5, len(t))
        spot[c], perp[c] = pd.Series(s, index=hours), px.drop(index=hours[gone[gone % 3 == 0]])
        funding[c] = (t + rng.integers(0, 20, len(t)), f)
    return pd.DataFrame(spot), perp, funding


def seg(w, weeks=30, first=M0, name="1", coins=COINS):
    return s20.make_segment(name, first, weeks, *w, list(coins))


def plain(w):
    """The same inputs in the second version's shape."""
    spot, perp, funding = w
    return ({c: {int(t): float(v) for t, v in spot[c].items() if np.isfinite(v)} for c in spot},
            {c: {int(t): tuple(map(float, v)) for t, v in zip(perp[c].index, perp[c].to_numpy())} for c in spot},
            {c: list(zip(funding[c][0].tolist(), funding[c][1].tolist())) for c in spot})


def flat(weeks=2, price=100.0, perp=100.0, rate=0.0):
    """Two coins, constant prices and funding: everything can be checked by hand."""
    hours = M0 + H * np.arange(168 * weeks + 1, dtype="int64")
    t = np.arange(M0 - 28 * D, hours[-1] + 1, 8 * H, dtype="int64")
    px = pd.DataFrame({**dict.fromkeys(PRICES, perp), "qv": 1.0}, index=hours)
    return pd.DataFrame({c: pd.Series(price, index=hours) for c in "AB"}), {c: px.copy() for c in "AB"}, \
        {c: (t, np.full(len(t), rate)) for c in "AB"}


def move(w, coin, when, factor, high=None):
    spot, perp, funding = w[0].copy(), {c: v.copy() for c, v in w[1].items()}, w[2]
    spot.loc[spot.index >= when, coin] *= factor
    perp[coin].loc[perp[coin].index >= when, PRICES] *= factor
    if high:
        perp[coin].loc[when, "high"] = high
    return spot, perp, funding


def two(w, weeks=2, on=None, **kw):
    """(profit per week and coin, simulation) of a two-coin world; both always on unless `on` is given."""
    on = np.ones((weeks, 2), bool) if on is None else np.array(on)
    sim = s20.simulate(seg(w, weeks, coins="AB"), on, **kw)
    return s20.weekly(sim, on), sim


# ---------------------------------------------------------------- the fixed numbers
def test_constants_are_the_protocols():
    text = (s20.ROOT / "reports" / "study_020_protocol.md").read_text(encoding="utf-8")
    assert (s20.ON, s20.OFF, s20.RESET, s20.LIQUIDATION, s20.SAFE, s20.MIN_YEARLY, s20.NW_LAGS) == (0.15, 0.10, 0.25, 1.9, 0.05, 0.08, 8)
    assert (s20.SPOT_SIDE, s20.PERP_SIDE, s20.SPOT_HARD, s20.PERP_HARD) == (13e-4, 8e-4, 16e-4, 11e-4)
    assert (s20.MAX_WEEK_LOSS, s20.MAX_FALL, s20.BEST_WEEKS, s20.MIN_RECENT, s20.RECENT_MS) == (0.05, 0.10, 10, 52, 1_736_121_600_000)
    assert sum(w for _, _, w, _, _ in s20.SEGMENTS) == 286 and len(pf.MONTHS) * 8 == 536
    used = set()
    for name, first, weeks, _, _ in s20.SEGMENTS:
        last, end = (pd.Timestamp(first) + pd.Timedelta(days=7 * k) for k in (weeks - 1, weeks))
        assert re.search(rf"\| {name} \| {first} → {last.date()} \| {weeks} \| {end.date()} \|", text)
        assert pd.Timestamp(first).weekday() == 0
        used |= set(pd.period_range(first, end, freq="M").astype(str))
    assert used == set(pf.MONTHS)
    # the last price of segment 2 is an hour before the first bar of history_2y's used test split (2026-04-27 01:00)
    assert s20._ms("2024-09-23") + 83 * W == s20._ms("2026-04-27")


# ---------------------------------------------------------------- signal
def test_funding_window_excludes_the_payment_at_the_decision():
    t = np.arange(M0 - 28 * D, M0 + 1, 8 * H) + 3                          # a few ms late, as in the real files
    r = np.zeros(len(t))
    r[-1] = 1.0                                                            # paid at the decision itself: not known yet
    assert s20.yearly_funding(t, r, np.array([M0]))[0] == 0
    r[0] = 0.01                                                            # exactly 28 days earlier: counts
    assert s20.yearly_funding(t, r, np.array([M0]))[0] == pytest.approx(0.01 * 365 / 28)


def test_uncovered_funding_history_keeps_a_coin_off():
    t = np.arange(M0 - 28 * D, M0, 8 * H)

    def ok(times):
        return np.isfinite(s20.yearly_funding(times, np.full(len(times), 1e-3), np.array([M0]))[0])
    assert ok(t) and ok(t[1:])
    assert not ok(t[2:]) and not ok(np.delete(t, 40)) and not ok(t[:-1]) and not ok(t[:0])
    assert s20.switch(np.array([[np.nan], [0.2], [np.nan], [0.12]])).ravel().tolist() == [False, True, False, False]


def test_switch_remembers_its_state():
    A = np.array([0.12, 0.15, 0.10, 0.0999, 0.14, 0.2])[:, None]
    assert s20.switch(A).ravel().tolist() == [False, True, True, False, False, True]


def test_the_future_never_changes_the_past():
    w = world(20, 3, level=0.13, wander=0.3, jumps=3)
    s = seg(w, 20)
    on = s20.switch(s.A)
    p = s20.weekly(s20.simulate(s, on), on)
    cut = M0 + 11 * W
    spot, perp, funding = w[0].copy(), {c: v.copy() for c, v in w[1].items()}, {}
    spot.loc[spot.index > cut] *= 3
    for c, v in perp.items():
        v.loc[v.index > cut, PRICES] *= 5
        v.loc[cut, ["high", "close"]] *= 5                                 # the hour that starts at the cut ends after it
        funding[c] = (w[2][c][0], np.where(w[2][c][0] >= cut, 0.01, w[2][c][1]))
    s2 = seg((spot, perp, funding), 20)
    on2 = s20.switch(s2.A)
    p2 = s20.weekly(s20.simulate(s2, on2), on2)
    assert 0 < on.sum() < on.size
    np.testing.assert_array_equal(on[:12], on2[:12])                       # the decision at the cut uses nothing at or after it
    np.testing.assert_array_equal(p[:10], p2[:10])
    assert not np.allclose(p[12:], p2[12:])


# ---------------------------------------------------------------- bookkeeping by hand (slot 1/2, each leg 1/4 of the capital)
def test_flat_prices_pay_funding_minus_costs():
    p, sim = two(flat(rate=1e-4))
    assert sim["funding"].sum(axis=0) == pytest.approx([0.25 * 42e-4] * 2)   # 42 payments of 1 bp in two weeks
    assert p[0] == pytest.approx([0.25 * (21e-4 - 21e-4)] * 2, abs=1e-12)    # opening costs 13 + 8 bp
    assert p.sum(axis=0) == pytest.approx([0.25 * (42e-4 - 42e-4)] * 2, abs=1e-12)


def test_each_payment_belongs_to_the_position_held_until_then():
    w = flat(3)
    for c in "AB":
        t, r = w[2][c]
        w[2][c] = (t, np.where(t == M0 + W, 0.01, np.where(t == M0 + 2 * W, 0.02, r)))
    p, sim = two(w, 3, [[False, False], [True, False], [False, False]])
    assert sim["funding"].sum(axis=0) == pytest.approx([0.25 * 0.02, 0])     # opened at week 1's start: not the 0.01
    assert p[1, 0] == pytest.approx(0.25 * (0.02 - 42e-4)) and p[0, 0] == p[2, 0] == 0 and not p[:, 1].any()


def test_neither_leg_is_larger_than_half_the_slot():
    for s, p in ((100.0, 125.0), (125.0, 100.0)):
        q = 0.25 / 125
        assert two(flat(price=s, perp=p))[1]["opened"][0] == pytest.approx([q * s * 13e-4 + q * p * 8e-4] * 2)


def test_reset_at_25_percent_and_not_before():
    for factor, n in ((1.2499, 0), (1.25, 1), (0.7501, 0), (0.75, 1)):
        _, sim = two(move(flat(), "A", M0 + 2 * D + 5 * H, factor))
        assert sim["resets"] == n and not sim["liquidations"]
        assert sim["price"].sum() == pytest.approx(0, abs=1e-12)             # both legs moved alike
        if n:
            q0, q1, px = 0.25 / 100, 0.25 / (100 * factor), 100 * factor
            assert sim["opened"][3, 0] == pytest.approx(abs(q1 - q0) * px * 21e-4) and sim["opened"][2, 0] == 0


def test_liquidation_costs_the_whole_cover_and_leaves_the_coins_unhedged():
    when = M0 + 2 * D + 5 * H
    _, sim = two(move(flat(), "A", when, 1.5, high=190.0))
    assert sim["liquidations"] == [(0, when)] and sim["resets"] == 1
    assert sim["liq"].sum() == pytest.approx(-0.25) and sim["price"][3, 0] == pytest.approx(0.25 * 0.5)
    q0, q1 = 0.25 / 100, 0.25 / 150
    assert sim["opened"][3, 0] == pytest.approx((q0 - q1) * 150 * 13e-4 + q1 * 150 * 8e-4)
    assert not two(move(flat(), "A", when, 1.5, high=189.9))[1]["liquidations"]


def test_earlier_marks_do_not_change_what_a_liquidation_costs():
    w = move(move(flat(), "A", M0 + D + H, 1.2), "A", M0 + 2 * D + 5 * H, 1.3, high=195.0)
    sim = two(w)[1]
    assert len(sim["liquidations"]) == 1                                     # 20 % of the cover had been marked the day before
    assert sim["liq"].sum() - 0.25 * 0.2 == pytest.approx(-0.25)


def test_missing_prices():
    on, w = np.ones((6, 8), bool), world(6, 1, jumps=2)
    w[0].iloc[24 * 3, 0] = np.nan                                            # a Thursday midnight: no check, no mark
    sim = s20.simulate(seg(w, 6), on)
    assert all(sim[k][3, 0] == 0 for k in ("price", "funding", "liq", "opened")) and sim["funding"][4, 0] != 0
    assert np.isfinite(s20.weekly(sim, on)).all()
    w[0].iloc[168 * 2, 0] = np.nan
    with pytest.raises(ValueError, match="no price on Monday 2021-01-18"):
        s20.simulate(seg(w, 6), on)
    bad = world(2, 1)
    bad[1]["A"].iloc[30, 4] = 0                                              # an hour without trades is not a price
    bad[1]["B"].iloc[31, 1] = 0.1                                            # a high below the open is not either
    assert np.argwhere(np.isnan(seg(bad, 2).perp)).tolist() == [[30, 0], [31, 1]]


# ---------------------------------------------------------------- the second version
@pytest.mark.parametrize("seed", range(6))
def test_agrees_with_the_second_version(seed):
    """Wild made-up markets: jumps to liquidation, missing hours, wandering funding, three segments, part of them since 2025."""
    firsts, weeks = [M0, s20._ms("2024-09-23"), s20._ms("2026-09-21")], [20, 20, 3]
    level = np.linspace(0.02, 0.4, 8) if seed % 2 else 0.14
    ws = [world(n, 10 * seed + i, level, f, sd=0.006, jumps=4, gaps=60, wander=0.2, basis=0.002)
          for i, (f, n) in enumerate(zip(firsts, weeks))]
    got = s20.evaluate([seg(w, n, f, str(i + 1)) for i, (w, n, f) in enumerate(zip(ws, weeks, firsts))], COINS)
    spot, perp, funding = {}, {}, {}
    for w in ws:
        s, q, f = plain(w)
        for c in COINS:
            spot[c], perp[c], funding[c] = spot.get(c, {}) | s[c], perp.get(c, {}) | q[c], funding.get(c, []) + f[c]
    want = reference(spot, perp, funding, list(zip(firsts, weeks)))
    for h in s20.HYP:
        g, r = got["summary"]["hypotheses"][h], want[h]
        np.testing.assert_allclose(got["weekly"][f"{h}_profit"], r["p"], rtol=0, atol=1e-12)
        np.testing.assert_allclose(got["weekly"][f"{h}_excess"], r["x"], rtol=0, atol=1e-12)
        for a, b in (("t", r["t"]), ("p_one_sided", r["p_value"]), ("yearly_on_capital_used", r["yearly"][0]),
                     ("yearly_with_doubled_spreads", r["yearly"][1]), ("excess_since_2025", r["recent"]), ("largest_fall", r["fall"]),
                     ("worst_week", r["worst_week"]), ("excess_without_10_best_weeks", r["without_10"]),
                     ("excess_without_best_coin", r["without_coin"]), ("coin_weeks_since_2025", r["recent_on"])):
            assert g[a] == pytest.approx(b, rel=1e-8, abs=1e-11, nan_ok=True), (h, a)
        assert {c: g[c] for c in "SERLB"} == r["criteria"] and g["verdict"] == r["verdict"]
        assert sum(got["summary"]["descriptive"][h]["split"].values()) == pytest.approx(g["total_profit"], abs=1e-12)
    h1, h2 = (got["summary"]["hypotheses"][h] for h in s20.HYP)
    assert h2["liquidations"] > 0 and h2["resets"] > 10 and 0 < h1["coin_weeks_on"] < 43 * 8


# ---------------------------------------------------------------- does the study find what is there, and nothing else
def three(level):
    return [seg(world(n, i, lv, f, sd=0.004), n, f, str(i + 1))
            for i, (f, n, lv) in enumerate(zip([M0, s20._ms("2024-09-23"), s20._ms("2026-09-21")], [60, 40, 6], level))]


def test_planted_effects_get_the_right_verdicts():
    def hyp(*level):
        return s20.evaluate(three(level), COINS)["summary"]["hypotheses"]
    rich = hyp(0.4, 0.4, 0.4)
    assert rich["H1"]["verdict"] == rich["H2"]["verdict"] == "PASS"
    assert rich["H2"]["yearly_on_capital_used"] == pytest.approx(0.2, abs=0.03)          # half the money earns 40 %
    gone = hyp(0.5, 0.03, 0.03)                                                          # paid once, not since
    assert gone["H1"]["verdict"] == "DORMANT" and gone["H1"]["coin_weeks_since_2025"] == 0 and gone["H2"]["R"] is False
    poor = hyp(0.06, 0.06, 0.06)                                                         # 3 % on the money: below the safe 5 %
    assert poor["H2"]["verdict"] == poor["H1"]["verdict"] == "FAIL" and poor["H2"]["t"] < -3
    assert poor["H1"]["coin_weeks_on"] == 0 and poor["H1"]["p_one_sided"] == 1.0         # never on: nothing to test


def test_noise_rarely_looks_significant():
    """Weekly numbers without an edge but with memory, as funding has: near 5 % may look significant."""
    rng, hits = np.random.default_rng(5), 0
    for _ in range(400):
        x = rng.normal(0, 0.002, 286) + np.convolve(rng.normal(0, 0.002, 289), np.ones(4) / 4, "valid")
        b, se = s20._fit(s20.nw_ols, x, np.ones((286, 1)), s20.NW_LAGS)
        hits += s20._p(b[0] / se[0], True) < 0.05
    assert hits / 400 < 0.10


def test_verdict_table():
    ok = dict.fromkeys("SERLB", True) | {"coin_weeks_since_2025": 52}
    few = ok | {"coin_weeks_since_2025": 51}
    assert s20.verdict("H1", ok) == s20.verdict("H2", few) == "PASS"
    assert s20.verdict("H1", few) == s20.verdict("H1", few | {"R": False}) == "DORMANT"
    assert s20.verdict("H1", ok | {"R": False}) == s20.verdict("H2", few | {"R": False}) == "FAIL"
    assert all(s20.verdict("H1", few | {c: False}) == "FAIL" for c in "SELB")


def test_forced_closing_hits_the_worst_days():
    w = flat()
    for c in "AB":
        w = move(w, c, M0 + 4 * D + 7 * H, 0.9)
    days = s20.crash_days([seg(w, 2, coins="AB")], 1)
    assert days[0][:2] == (0, 4) and days[0][2] == pytest.approx(-0.1)
    assert two(w)[1]["price"].sum() == pytest.approx(0, abs=1e-12)
    hit = two(w, forced=frozenset({4}))[1]
    assert hit["price"].sum() == pytest.approx(-2 * 0.25 * 0.1) and hit["resets"] == 2


# ---------------------------------------------------------------- downloads
GOOD = "https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2021-01.zip"
DAILY = "https://data.binance.vision/data/futures/um/daily/klines/SOLUSDT/1h/SOLUSDT-1h-2022-02-26.zip"


def test_only_the_eight_coins_hourly_files_are_allowed():
    for c in ("BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"):
        for m in pf.MONTHS:
            url = pf.URL.format(sym=f"{c}USDT", month=m)
            feeds._check_file(url)
            feeds._check_file(url + ".CHECKSUM")
    for c in pf.FILL_ASSETS:
        for d in pf.FILL_DAYS:
            feeds._check_file(pf.DAY_URL.format(sym=f"{c}USDT", day=d))
    assert pf.DAY_URL.format(sym="SOLUSDT", day="2022-02-26") == DAILY
    for bad in (GOOD.replace("1h", "1d"), GOOD.replace("BTC", "LTC"), GOOD.replace("/um/", "/cm/"), GOOD.replace("klines", "markPriceKlines"),
                GOOD.replace("BTCUSDT-", "ETHUSDT-"), GOOD.replace("monthly", "daily"), GOOD.replace("BTCUSDT", "BTCUSD"), GOOD + "?a=1",
                DAILY.replace("SOL", "BTC"), DAILY.replace("2022", "2023"), DAILY.replace("-26.", "."), DAILY.replace("1h", "1m"),
                GOOD.replace("/futures/um/", "/spot/"), GOOD.replace("https", "http"), GOOD + ".exe", GOOD.replace("-01.", "-13.")):
        with pytest.raises(feeds.FeedError, match="refusing"):
            feeds._check_file(bad)


def files(assets, months, broken=()):
    out = {}
    for a in assets:
        for m in months:
            lo = s20._ms(m if len(m) == 10 else f"{m}-01")
            rows = ["open_time,open,high,low,close,volume,close_time,quote_volume,count,tb,tq,ignore"]
            rows += [f"{lo + H * i},{10 + i},{12 + i},{9 + i},{11 + i},5,{lo + H * i + H - 1},50,3,1,2,0" for i in range(24 if len(m) == 10 else 48)]
            name, buf = f"{a}USDT-1h-{m}", io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr(f"{name}.csv", "\n".join(rows) + "\n")
            url, data = (pf.DAY_URL if len(m) == 10 else pf.URL).format(sym=f"{a}USDT", day=m, month=m), buf.getvalue()
            sha = "0" * 64 if (a, m) in broken else hashlib.sha256(data).hexdigest()
            out[url], out[url + ".CHECKSUM"] = data, f"{sha}  {name}.zip\n".encode()
    return out


def test_download_round_trip_and_once_only(tmp_path):
    web, kw = files("AB", ["2021-01", "2021-02"]), dict(base=tmp_path, log=lambda m: None, sleep=lambda s: None, workers=2)
    man = pf.fetch_dataset(["A", "B"], "x", ["2021-01", "2021-02"], get=web.__getitem__, **kw)
    got = pf.load_perp(["A", "B"], "x", tmp_path)
    assert man["assets"]["A"]["rows"] == 96 and got["B"].loc[s20._ms("2021-02-01") + H].tolist() == [11, 13, 10, 12, 50]
    assert len(pf.fingerprint("x", tmp_path)) == 16
    with pytest.raises(SystemExit, match="fetched once"):
        pf.fetch_dataset(["A", "B"], "x", ["2021-01"], get=web.__getitem__, **kw)
    f = tmp_path / "x" / "AUSDT.parquet"
    f.write_bytes(f.read_bytes() + b"x")
    with pytest.raises(ValueError, match="does not match its manifest"):
        pf.load_perp(["A"], "x", tmp_path)


def test_daily_files_fill_only_what_is_missing(tmp_path):
    kw = dict(base=tmp_path, log=lambda m: None, sleep=lambda s: None, workers=1)
    pf.fetch_dataset(["A"], "m", ["2021-01"], get=files("A", ["2021-01"]).__getitem__, **kw)        # holds January 1 and 2
    man = pf.fetch_dataset(["A"], "d", ["2021-01-01", "2021-01-03"], get=files("A", ["2021-01-01", "2021-01-03"]).__getitem__, **kw)
    assert "/daily/" in man["endpoint"] and man["assets"]["A"]["rows"] == 48
    month, days = pf.load_perp(["A"], "m", tmp_path), pf.load_perp(["A"], "d", tmp_path)
    got = pf.filled(month, days)["A"]
    assert len(got) == 72 and got.index.is_monotonic_increasing and got.index.is_unique
    pd.testing.assert_frame_equal(got.iloc[:48], month["A"])
    pd.testing.assert_frame_equal(got.iloc[48:], days["A"].iloc[24:])
    wrong = {"A": days["A"].copy()}
    wrong["A"].iloc[3, 1] += 1e-9
    for d in (wrong, {"A": days["A"].iloc[24:]}):                              # a differing candle; no shared day to compare
        with pytest.raises(SystemExit, match="disagree"):
            pf.filled(month, d)


def test_a_broken_file_stops_the_download(tmp_path):
    web, calls = files("AB", ["2021-01"], broken={("B", "2021-01")}), []

    def get(url):
        calls.append(url)
        return web[url]
    with pytest.raises(SystemExit, match="1 of 2 files failed 3 times"):
        pf.fetch_dataset(["A", "B"], "x", ["2021-01"], base=tmp_path, get=get, log=lambda m: None, sleep=lambda s: None, workers=1)
    assert sum(u.endswith("BUSDT-1h-2021-01.zip") for u in calls) == 3 and not (tmp_path / "x").exists()


# ---------------------------------------------------------------- run once
def test_run_is_once_only_and_stops_on_missing_mondays(tmp_path, monkeypatch):
    out = tmp_path / "study_020"
    monkeypatch.setattr(s20, "OUT", out)
    segs = three((0.3, 0.3, 0.3))
    spot = segs[0].spot.copy()
    spot[168, 0] = np.nan
    monkeypatch.setattr(s20, "load", lambda: ([replace(segs[0], spot=spot), *segs[1:]], COINS, {}))
    with pytest.raises(SystemExit, match="A 2021-01-11.*needs an amendment"):
        s20.run()
    assert not out.exists()
    monkeypatch.setattr(s20, "load", lambda: (segs, COINS, {"perp": "x"}))
    s20.run()
    s = json.loads((out / "summary.json").read_text())
    assert s["hypotheses"]["H1"]["verdict"] in ("PASS", "DORMANT", "FAIL") and s["data"]["missing_monday_prices"] == []
    assert len(pd.read_csv(out / "weekly.csv")) == 106
    with pytest.raises(SystemExit, match="once only"):
        s20.run()


def test_check_reports_counts_and_dates_only():
    w = world(6, 2)
    w[1]["C"].loc[M0 + 9 * D, PRICES] = [20.0, 21.0, 19.0, 20.0]
    c = s20.check_counts([seg(w, 6)], COINS)
    assert c["gaps_above_10pct"] == ["C 2021-01-13"] and c["missing_monday_prices"] == []
    assert c["segments"]["1"]["payments_per_coin_min_max"] == [127, 127] and c["segments"]["1"]["payments_expected_at_8h"] == 127
    assert not re.search(r"profit|excess|yearly|return", json.dumps(c))


def test_nothing_else_imports_the_study():
    for f in (s20.ROOT / "backend" / "cit").rglob("*.py"):
        assert f.name == "study020.py" or "study020" not in f.read_text(encoding="utf-8"), f
