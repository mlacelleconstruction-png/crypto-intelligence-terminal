"""Study 020 runner — implements reports/study_020_protocol.md (collecting the funding fee, hedged, only when it is high).

    python -m cit.study020 check   # counts and dates only; no profit, funding level or return
    python -m cit.study020 run     # once only; refuses a second run

A calculation on historical prices. It opens no position anywhere, reads no setting about shorts or leverage, and no paper or
live code imports it. 286 Monday decisions in three segments. All amounts are shares of the starting capital.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .funding import funding_fingerprint, load_funding
from .perp import FILL, FILL_ASSETS, HOUR_MS, filled, fingerprint, load_perp
from .study011 import holm
from .study015 import DAY_MS, WEEK_MS, _fit, _json, _p, nw_ols
from .study017 import _log, _ms, _ts

OUT = ROOT / "reports" / "study_020"
SEGMENTS = (("1", "2021-01-04", 193, "history_2020", "history_2020"),        # name, first Monday, weeks, spot, funding
            ("2", "2024-09-23", 83, "history_2y", "history_2y"),
            ("3", "2026-09-21", 10, "forward_2026q4", "history_2y"))
HYP = ("H1", "H2")
LOOKBACK_MS, YEAR_DAYS = 28 * DAY_MS, 365
ON, OFF = 0.15, 0.10
SPOT_SIDE, PERP_SIDE = 13e-4, 8e-4
SPOT_HARD, PERP_HARD = 16e-4, 11e-4
RESET, LIQUIDATION = 0.25, 1.90
SAFE, MIN_YEARLY, NW_LAGS, ALPHA = 0.05, 0.08, 8, 0.05
MAX_WEEK_LOSS, MAX_FALL, BEST_WEEKS = 0.05, 0.10, 10
RECENT_MS, MIN_RECENT = _ms("2025-01-06"), 52
ODD_GAP, CRASH_DAYS = 0.10, 5


@dataclass(frozen=True)
class Seg:
    """Hourly arrays from the first Monday 00:00 to the 00:00 that ends the last week, both included: (168 x weeks + 1, A)."""
    name: str
    first_ms: int
    weeks: int
    spot: np.ndarray          # open of the 5-minute bar at the hour
    perp: np.ndarray          # open of the hourly candle; NaN where the candle is missing or not valid
    high: np.ndarray
    close: np.ndarray
    rate: np.ndarray          # funding paid at the hour (0 = none)
    payments: np.ndarray      # (A,) number of funding payments inside the segment
    A: np.ndarray             # (weeks, A) trailing 28-day funding per year at each Monday; NaN = not covered

    @property
    def mondays(self) -> np.ndarray:
        return self.first_ms + WEEK_MS * np.arange(self.weeks, dtype="int64")


# ---------------------------------------------------------------- signal
def hour_of(t: np.ndarray) -> np.ndarray:
    return (np.asarray(t, "int64") + HOUR_MS // 2) // HOUR_MS * HOUR_MS


def yearly_funding(times: np.ndarray, rates: np.ndarray, mondays: np.ndarray) -> np.ndarray:
    """A(t): sum of the rates paid in [t - 28 days, t) x 365/28. NaN unless payments cover the whole window."""
    h, out = hour_of(times), np.full(len(mondays), np.nan)
    for i, t in enumerate(mondays):
        a, b = np.searchsorted(h, [t - LOOKBACK_MS, t])
        if b > a and h[a] <= t - LOOKBACK_MS + 8 * HOUR_MS and np.diff(np.append(h[a:b], t)).max() <= 9 * HOUR_MS:
            out[i] = rates[a:b].sum() * YEAR_DAYS / 28
    return out


def switch(A: np.ndarray, on: float = ON, off: float = OFF) -> np.ndarray:
    """H1 for one segment: on at A >= 15 %, off below 10 %, otherwise unchanged; off where A is unknown."""
    out, state = np.zeros(A.shape, bool), np.zeros(A.shape[1], bool)
    for w, a in enumerate(A):
        with np.errstate(invalid="ignore"):
            state = np.where(state, a >= off, a >= on)
        out[w] = state
    return out


# ---------------------------------------------------------------- the position, coin by coin
def simulate(s: Seg, on: np.ndarray, side: tuple[float, float] = (SPOT_SIDE, PERP_SIDE), reset: float = RESET,
             forced: frozenset = frozenset()) -> dict:
    """Profit by kind, per day and coin, in slots of 1/A of the capital. Entry d of `price`, `funding` and `liq` covers the day that
    ends at midnight d. `opened` is the cost of opening and resetting at d, `closed` that of closing at d.
    forced: days at whose start every short is closed and stays closed until the next check (descriptive)."""
    D, A = 7 * s.weeks + 1, s.spot.shape[1]
    slot, (cs, cp) = 1.0 / A, side
    out = {k: np.zeros((D, A)) for k in ("price", "funding", "liq", "opened", "closed")}
    resets, liquidations = 0, []
    pay = np.where(np.isfinite(s.perp), s.perp, pd.DataFrame(s.close).ffill().shift(1).to_numpy())
    for a in range(A):
        spot, perp, high, flow = s.spot[:, a], s.perp[:, a], s.high[:, a], s.rate[:, a] * pay[:, a]
        held, coins, short, ref, booked, m_spot, m_perp = False, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
        funding = liq = 0.0                                                # since the last midnight with both prices
        for d in range(D):
            i = 24 * d
            if short > 0:                                                  # the day that ends now
                hit = np.nonzero(high[i - 24:i] >= LIQUIDATION * ref)[0]
                last = i - 24 + int(hit[0]) if len(hit) else i
                f = s.rate[i - 23:last + 1, a] != 0
                funding += short * flow[i - 23:last + 1][f].sum()
                if len(hit):
                    liq = -slot / 2 - booked
                    short = 0.0
                    liquidations.append((a, s.first_ms + HOUR_MS * last))
            ok, monday = np.isfinite(spot[i]) and np.isfinite(perp[i]), d % 7 == 0
            want = bool(on[d // 7, a]) if d < D - 1 else False
            if not ok:
                if monday and (held or want):
                    raise ValueError(f"segment {s.name}: no price on Monday {_ts(s.first_ms + DAY_MS * d)} for coin {a}")
                continue
            out["funding"][d, a], out["liq"][d, a], funding, liq = funding, liq, 0.0, 0.0
            if held:
                gain = -short * (perp[i] - m_perp)
                out["price"][d, a] = coins * (spot[i] - m_spot) + gain
                booked += gain
            m_spot, m_perp = spot[i], perp[i]
            q = slot / 2 / max(spot[i], perp[i])
            if monday and held and not want:
                out["closed"][d, a] = coins * spot[i] * cs + short * perp[i] * cp
                held, coins, short = False, 0.0, 0.0
            elif (monday and want and not held) or (held and (short == 0 or abs(perp[i] / ref - 1) >= reset)):
                resets += held
                out["opened"][d, a] = abs(q - coins) * spot[i] * cs + abs(q - short) * perp[i] * cp
                held, coins, short, ref, booked = True, q, q, perp[i], 0.0
            if d in forced and short > 0:
                out["opened"][d, a] += short * perp[i] * cp
                short = 0.0
    return out | {"resets": resets, "liquidations": liquidations}


def weekly(sim: dict, on: np.ndarray) -> np.ndarray:
    """(weeks, A) profit. Funding and closing at the end of a week belong to it; opening and resets to the week that starts."""
    W, A = on.shape
    ends = (sim["price"] + sim["funding"] + sim["liq"] - sim["closed"])[1:].reshape(W, 7, A).sum(axis=1)
    return ends - sim["opened"][:-1].reshape(W, 7, A).sum(axis=1)


def running(sims: list[dict]) -> np.ndarray:
    """Profit so far at every midnight, after that moment's trades, over the joined segments."""
    return np.cumsum(np.concatenate([(x["price"] + x["funding"] + x["liq"] - x["closed"] - x["opened"]).sum(axis=1) for x in sims]))


def largest_fall(path: np.ndarray) -> float:
    path = np.concatenate([[0.0], path])
    return float((np.maximum.accumulate(path) - path).max())


# ---------------------------------------------------------------- criteria and verdict
def per_year(p: np.ndarray, on: np.ndarray) -> float:
    """Yearly return on the capital switched on."""
    used = on.mean(axis=1).sum()
    return float(p.sum() / used * YEAR_DAYS / 7) if used else float("nan")


def verdict(h: str, r: dict) -> str:
    rest = r["S"] and r["E"] and r["L"] and r["B"]
    if rest and r["R"] and (h == "H2" or r["coin_weeks_since_2025"] >= MIN_RECENT):
        return "PASS"
    if h == "H1" and rest and r["coin_weeks_since_2025"] < MIN_RECENT:
        return "DORMANT"
    return "FAIL"


def score(segs: list[Seg], ons: list[np.ndarray]) -> dict:
    """Every number behind the criteria for one hypothesis; S and the verdict need both hypotheses (Holm)."""
    sims, hard = [simulate(s, o) for s, o in zip(segs, ons)], [simulate(s, o, (SPOT_HARD, PERP_HARD)) for s, o in zip(segs, ons)]
    on, mondays = np.vstack(ons), np.concatenate([s.mondays for s in segs])
    P, P_hard = (np.vstack([weekly(x, o) for x, o in zip(xs, ons)]) for xs in (sims, hard))
    A = on.shape[1]
    X = P - SAFE * 7 / YEAR_DAYS * on / A
    p, x, path = P.sum(axis=1), X.sum(axis=1), running(sims)
    b, se = _fit(nw_ols, x, np.ones((len(x), 1)), NW_LAGS)
    t = float(b[0] / se[0]) if se[0] > 0 else float("nan")
    coin, recent = X.sum(axis=0), mondays >= RECENT_MS
    best10, best = float(np.sort(x)[::-1][:BEST_WEEKS].sum()), int(np.argmax(coin))
    r = {"mean_weekly_excess": float(x.mean()), "se": float(se[0]), "t": t, "p_one_sided": _p(t, True), "weeks": len(x),
         "weeks_with_a_coin_on": int(on.any(axis=1).sum()), "coin_weeks_on": int(on.sum()),
         "coin_weeks_since_2025": int(on[recent].sum()), "yearly_on_capital_used": per_year(p, on),
         "yearly_with_doubled_spreads": per_year(P_hard.sum(axis=1), on), "yearly_on_all_capital": float(p.mean() * YEAR_DAYS / 7),
         "total_profit": float(p.sum()), "total_excess": float(x.sum()), "excess_since_2025": float(x[recent].sum()),
         "worst_week": float(p.min()), "largest_fall": largest_fall(path), "excess_without_10_best_weeks": float(x.sum()) - best10,
         "best_coin": best, "excess_without_best_coin": float(x.sum() - coin[best]),
         "resets": sum(k["resets"] for k in sims), "liquidations": sum(len(k["liquidations"]) for k in sims)}
    r |= {"E": bool(r["yearly_on_capital_used"] >= MIN_YEARLY and r["yearly_with_doubled_spreads"] >= MIN_YEARLY),
          "R": r["excess_since_2025"] > 0, "L": bool(r["worst_week"] >= -MAX_WEEK_LOSS and r["largest_fall"] < MAX_FALL),
          "B": bool(r["excess_without_10_best_weeks"] > 0 and r["excess_without_best_coin"] > 0)}
    return r | {"_": {"on": on, "P": P, "X": X, "sims": sims, "path": path, "mondays": mondays}}


def evaluate(segs: list[Seg], assets: list[str]) -> dict:
    ons = {"H1": [switch(s.A) for s in segs], "H2": [np.ones(s.A.shape, bool) for s in segs]}
    res = {h: score(segs, ons[h]) for h in HYP}
    sig = holm({h: res[h]["p_one_sided"] for h in HYP}, ALPHA)
    for h in HYP:
        res[h]["S"] = bool(res[h]["mean_weekly_excess"] > 0 and sig[h])
        res[h]["verdict"] = verdict(h, res[h])
        res[h]["criteria_failed"] = [c for c in "SERLB" if not res[h][c]]
    mondays = res["H1"]["_"]["mondays"]
    out = pd.DataFrame({"decision": pd.to_datetime(mondays, unit="ms"), "segment": np.repeat([s.name for s in segs], [s.weeks for s in segs])})
    A = np.vstack([s.A for s in segs])
    for h in HYP:
        k = res[h]["_"]
        out[f"{h}_on"] = ["+".join(a for a, v in zip(assets, row) if v) for row in k["on"]]
        out[f"{h}_profit"], out[f"{h}_excess"] = k["P"].sum(axis=1), k["X"].sum(axis=1)
    for j, a in enumerate(assets):
        out[f"funding_{a}"] = A[:, j]
    hyp = {h: {k: v for k, v in res[h].items() if k != "_"} | {"best_coin": assets[res[h]["best_coin"]]} for h in HYP}
    return {"summary": {"hypotheses": hyp, "descriptive": {h: descriptive(segs, ons[h], res[h], assets) for h in HYP},
                        "yearly_funding_at_last_decision": dict(zip(assets, A[-1].tolist()))}, "weekly": out}


def crash_days(segs: list[Seg], n: int = CRASH_DAYS) -> list[tuple[int, int, float]]:
    """(segment, day, average change) of the n days with the largest falls of the 8 coins' average spot price."""
    rows = []
    for i, s in enumerate(segs):
        c = s.spot[::24]
        m = (c[1:] / c[:-1] - 1).mean(axis=1)
        rows += [(i, d, float(v)) for d, v in enumerate(m) if np.isfinite(v)]
    return sorted(rows, key=lambda r: r[2])[:n]


def descriptive(segs: list[Seg], ons: list[np.ndarray], r: dict, assets: list[str]) -> dict:
    k = r["_"]
    on, P, X, years = k["on"], k["P"], k["X"], pd.to_datetime(k["mondays"], unit="ms").year.to_numpy()

    def total(name):
        return float(sum(x[name].sum() for x in k["sims"]))

    def variant(**kw):
        sims = [simulate(s, o, **{n: v[i] if n == "forced" else v for n, v in kw.items()}) for i, (s, o) in enumerate(zip(segs, ons))]
        p = np.vstack([weekly(x, o) for x, o in zip(sims, ons)]).sum(axis=1)
        return {"total_profit": float(p.sum()), "yearly_on_capital_used": per_year(p, on), "worst_week": float(p.min()),
                "largest_fall": largest_fall(running(sims)), "resets": sum(x["resets"] for x in sims)}
    crash = crash_days(segs)
    forced = [frozenset(d for i, d, _ in crash if i == j) for j in range(len(segs))]
    return {"split": {"funding": total("funding"), "price_gap": total("price"), "liquidation": total("liq"),
                      "costs": -total("opened") - total("closed")},
            "by_year": {int(y): {"weeks": int((years == y).sum()), "coin_weeks_on": int(on[years == y].sum()),
                                 "profit": float(P[years == y].sum()), "excess": float(X[years == y].sum()),
                                 "yearly_on_capital_used": per_year(P[years == y].sum(axis=1), on[years == y])} for y in np.unique(years)},
            "by_coin": {a: {"weeks_on": int(on[:, j].sum()), "profit": float(P[:, j].sum()), "excess": float(X[:, j].sum())}
                        for j, a in enumerate(assets)},
            "reset_20pct": variant(reset=0.20), "reset_30pct": variant(reset=0.30),
            "forced_closing": variant(forced=forced) | {"days": [f"{_ts(segs[i].first_ms + DAY_MS * d).date()}: {v:+.1%}" for i, d, v in crash]},
            "liquidations": [f"{assets[a]} {_ts(t)}" for x in k["sims"] for a, t in x["liquidations"]]}


# ---------------------------------------------------------------- data
def make_segment(name: str, first_ms: int, weeks: int, spot: pd.DataFrame, perp: dict[str, pd.DataFrame], funding: dict,
                 assets: list[str]) -> Seg:
    """spot: 5-minute opens (index ts, one column per coin, NaN = not valid). Only the segment's own hours are taken over."""
    hours = first_ms + HOUR_MS * np.arange(168 * weeks + 1, dtype="int64")
    mondays = first_ms + WEEK_MS * np.arange(weeks, dtype="int64")
    cols = {k: np.full((len(hours), len(assets)), np.nan) for k in ("open", "high", "close")}
    rate, A, pays = np.zeros((len(hours), len(assets))), np.empty((weeks, len(assets))), np.zeros(len(assets), "int64")
    for j, a in enumerate(assets):
        c = perp[a].reindex(hours)
        px = c[["open", "high", "low", "close"]].to_numpy(float)
        with np.errstate(invalid="ignore"):
            ok = (np.isfinite(px) & (px > 0)).all(axis=1) & (c["qv"].to_numpy(float) > 0)
            ok &= (px[:, 1] >= px[:, [0, 3]].max(axis=1)) & (px[:, 2] <= px[:, [0, 3]].min(axis=1))
        for k in cols:
            cols[k][ok, j] = c[k].to_numpy(float)[ok]
        t, r = funding[a]
        h = hour_of(t)
        m = (h >= hours[0]) & (h <= hours[-1])
        np.add.at(rate[:, j], (h[m] - first_ms) // HOUR_MS, r[m])
        pays[j] = m.sum()
        A[:, j] = yearly_funding(t, r, mondays)
    return Seg(name, first_ms, weeks, spot.reindex(hours)[assets].to_numpy(float), cols["open"], cols["high"], cols["close"], rate,
               pays, A)


def load() -> tuple[list[Seg], list[str], dict]:
    cfg = load_config()
    assets, segs = list(cfg.data.assets), []
    perp = filled(load_perp(assets), load_perp(FILL_ASSETS, FILL))            # Amendment 1
    fps = {"perp": fingerprint(), "perp_days": fingerprint(FILL)}
    for name, first, weeks, spot_set, funding_set in SEGMENTS:
        lo, hi = _ms(first), _ms(first) + WEEK_MS * weeks
        p = load_panel(load_config(overrides={"data": {"dataset": spot_set}}))
        a, b = np.searchsorted(p.ts, [lo, hi + 1])                         # the 00:00 bar that ends the last week is the last one
        p = p.slice(int(a), int(b))
        assert p.kind == "HISTORICAL" and p.ts[0] == lo and p.ts[-1] == hi and list(p.assets) == assets
        fps[f"spot_{name}"], fps[f"funding_{funding_set}"] = p.fingerprint(), funding_fingerprint(funding_set)
        spot = pd.DataFrame(np.where(p.valid, p.open, np.nan), index=p.ts, columns=assets)
        segs.append(make_segment(name, lo, weeks, spot, perp, load_funding(funding_set, assets), assets))
    return segs, assets, fps


def check_counts(segs: list[Seg], assets: list[str]) -> dict:
    """What is missing or odd: counts and dates only."""
    out: dict = {"missing_monday_prices": [], "gaps_above_10pct": [], "segments": {}}
    for s in segs:
        sp, pp = s.spot[::24], s.perp[::24]
        none = ~(np.isfinite(sp) & np.isfinite(pp))
        with np.errstate(invalid="ignore"):
            odd = np.abs(pp / sp - 1) > ODD_GAP

        def names(m, days):
            return [f"{assets[a]} {_ts(s.first_ms + DAY_MS * int(days[d])).date()}" for d, a in zip(*np.nonzero(m))]
        out["missing_monday_prices"] += names(none[::7], np.arange(0, len(none), 7))
        out["gaps_above_10pct"] += names(odd, np.arange(len(odd)))
        out["segments"][s.name] = {
            "weeks": s.weeks, "other_midnights_missing": int(none.sum() - none[::7].sum()),
            "spot_hours_missing": int(np.isnan(s.spot).sum()), "perp_hours_missing": int(np.isnan(s.perp).sum()),
            "coin_weeks_without_full_funding_history": int(np.isnan(s.A).sum()),
            "payments_per_coin_min_max": [int(s.payments.min()), int(s.payments.max())], "payments_expected_at_8h": 21 * s.weeks + 1}
    return out


def check() -> dict:
    segs, assets, _ = load()
    c = check_counts(segs, assets)
    _log(json.dumps(c, indent=1))
    return c


def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 020 has already been run; it is run once only")
    segs, assets, fps = load()
    counts = check_counts(segs, assets)
    if counts["missing_monday_prices"]:
        raise SystemExit(f"no price on {counts['missing_monday_prices']}: the protocol needs an amendment first")
    r = evaluate(segs, assets)
    s = r["summary"] | {"data": counts, "fingerprints": fps, "protocol": "reports/study_020_protocol.md",
                        "costs_bp": {"spot": SPOT_SIDE * 1e4, "perpetual": PERP_SIDE * 1e4, "doubled_spreads": [SPOT_HARD * 1e4, PERP_HARD * 1e4]},
                        "history_2y_test_split": "not read (last price 2026-04-27 00:00)",
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    text = json.dumps(s, indent=2, default=_json)
    OUT.mkdir(parents=True, exist_ok=True)
    r["weekly"].to_csv(OUT / "weekly.csv", index=False)
    tmp = OUT / "summary.json.tmp"                     # last and in one step: the run-once guard looks at summary.json
    tmp.write_text(text)
    os.replace(tmp, OUT / "summary.json")
    _log(json.dumps(s["hypotheses"], default=_json, indent=1))


if __name__ == "__main__":
    {"run": run, "check": check}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
