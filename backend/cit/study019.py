"""Study 019 runner — implements reports/study_019_protocol.md (weekly signals on a much wider set of coins).

    python -m cit.study019 check   # counts of files, gaps and breaks only; no returns
    python -m cit.study019 run     # once only; refuses a second run

334 Monday decisions, 2020-07-06 .. 2026-11-23. Each week the 30 most-traded qualifying coins outside the project's 8
form the basket. H1 holds the 6 strongest over 21 days, H2 the 6 with the lowest 180-day volatility. Signals use daily
candles up to Sunday's close; trades fill at Monday's open. Weekly returns are simple returns. Holm at 5 % across the two.
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .archive import Daily, fingerprint, load_daily
from .config import ROOT
from .study011 import holm
from .study015 import DAY_MS, NW_LAGS, WEEK_MS, _fit, _json, _p, nw_ols, pick
from .study017 import _log, _ms, _ts, random_picks, seg_changes

OUT = ROOT / "reports" / "study_019"
DATASET, PAIRS = "wide_2020", ROOT / "reports" / "study_019_pairs.csv"
FIRST_MS, N_WEEKS = 1_593_993_600_000, 334      # Monday 2020-07-06; the last decision is Monday 2026-11-23
BLOCK_EDGES = (100, 217)                        # weeks 1-100, 101-217, 218-334
N_CLOSES, STRENGTH_DAYS, VOLUME_DAYS = 181, 21, 30
MIN_VOLUME, MIN_VOL, UNIVERSE, MIN_UNIVERSE, HOLD = 1e6, 0.01, 30, 20, 6
JUMP_HI, JUMP_LO, HAIRCUT = 2.0, 0.5, 0.10
SIDE, SIDE_HARD = 20e-4, 30e-4
HYP = ("H1", "H2")
Z_CRIT, ALPHA, SMALL = 1.645, 0.05, 0.005       # SMALL: 0.5 % a week, the "too small to matter" line
MIN_WEEKS, MIN_COINS, MAX_UNCHANGED = 250, 10, 0.90
SEED, N_RANDOM = 19, 1000
DAY_MOVE = 5.0                                  # Amendment 1: days moving more than 5x from open to close are listed ...
UNIT_DAYS: tuple[tuple[str, str], ...] = ()     # ... and the documented unit changes among them (pair, date) are not valid days
HOLE_PAIRS, HOLE_DAYS = 10, 7                   # Amendment 1: this many pairs gone together and back within 7 days = archive fault


# ---------------------------------------------------------------- series, signals, outcomes
@dataclass(frozen=True)
class Series:
    """Unbroken runs of valid days. n: valid days in a row up to and including this one (0 = not valid). cont: the run
    continues from the day before. end: index of the last day of the run (outcomes only; it looks ahead)."""
    valid: np.ndarray
    cont: np.ndarray
    n: np.ndarray
    end: np.ndarray


def series(d: Daily) -> Series:
    with np.errstate(invalid="ignore", divide="ignore"):
        px = np.stack([d.open, d.high, d.low, d.close])
        valid = (np.isfinite(px) & (px > 0)).all(axis=0) & np.isfinite(d.qv) & (d.qv > 0)
        valid &= (d.high >= np.maximum(d.open, d.close)) & (d.low <= np.minimum(d.open, d.close))
        for pair, date in UNIT_DAYS:
            valid[(_ms(date) - d.day[0]) // DAY_MS, d.symbols.index(pair)] = False
        ratio = d.open[1:] / d.close[:-1]
        cont = np.zeros_like(valid)
        cont[1:] = valid[1:] & valid[:-1] & (ratio <= JUMP_HI) & (ratio >= JUMP_LO)
    n, end = np.zeros(valid.shape, "int64"), np.tile(np.arange(len(valid))[:, None], (1, valid.shape[1]))
    for t in range(len(valid)):
        n[t] = np.where(valid[t], np.where(cont[t], n[t - 1] if t else 0, 0) + 1, 0)
    for t in range(len(valid) - 2, -1, -1):
        end[t] = np.where(cont[t + 1], end[t + 1], t)
    return Series(valid, cont, n, end)


def monday_index(d: Daily, first_ms: int, n_weeks: int) -> np.ndarray:
    """Day index of each decision Monday and of the Monday that ends the last week."""
    idx = int((first_ms - d.day[0]) // DAY_MS) + 7 * np.arange(n_weeks + 1)
    if idx[0] < N_CLOSES or idx[-1] >= len(d.day) or (d.day[idx] != first_ms + WEEK_MS * np.arange(n_weeks + 1)).any():
        raise ValueError("the daily data do not cover every decision")
    return idx


def signals(d: Daily, s: Series, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(strength, volatility, qualifies) per coin from days up to and including t, the Sunday before a decision."""
    A = len(d.symbols)
    strength, vol, vmed = (np.full(A, np.nan) for _ in range(3))
    old = np.nonzero(s.n[t] >= N_CLOSES)[0]
    c = np.log(d.close[t - N_CLOSES + 1:t + 1, old])
    strength[old] = c[-1] - c[-1 - STRENGTH_DAYS]
    vol[old] = np.diff(c, axis=0).std(axis=0, ddof=1)
    vmed[old] = np.median(d.qv[t - VOLUME_DAYS + 1:t + 1, old], axis=0)
    with np.errstate(invalid="ignore"):
        liquid = np.where((vol >= MIN_VOL) & (vmed >= MIN_VOLUME), vmed, np.nan)
    q = np.zeros(A, bool)
    q[pick(liquid, UNIVERSE, lowest=False)] = True
    return np.where(q, strength, np.nan), np.where(q, vol, np.nan), q


def outcomes(d: Daily, s: Series, mon: np.ndarray, haircut: float = HAIRCUT, late: bool = False):
    """(R, sold) per week and coin. R: simple return from this Monday's open to the next one's (late: closes); NaN when
    the coin does not trade on this Monday. sold: its series broke before the next Monday, so it left at the last close
    minus the haircut."""
    P = d.close if late else d.open
    m, nxt = mon[:-1], mon[1:]
    trades, whole = s.cont[m], s.end[m] >= nxt[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        last = np.take_along_axis(d.close, s.end[m], axis=0) * (1 - haircut)
        R = np.where(whole, P[nxt], last) / P[m] - 1
    return np.where(trades, R, np.nan), trades & ~whole


# ---------------------------------------------------------------- weekly strategy
def targets(picks: list[list[int]], R: np.ndarray, size: int | None = None) -> np.ndarray:
    """Equal weights (1/size, or 1/number of picks); a pick that does not trade on Monday stays in cash."""
    W = np.zeros(R.shape)
    for w, p in enumerate(picks):
        W[w, p] = 1.0 / (size or max(len(p), 1))
    return np.where(np.isfinite(R), W, 0.0)


def simulate(W: np.ndarray, R: np.ndarray, sold: np.ndarray, seg: np.ndarray, side: float) -> dict:
    """Each stretch of neighbouring evaluated weeks starts in cash and pays its own final sale. Costs: side x all changes
    in weight, plus side x the value of a coin sold mid-week."""
    n, R0 = len(W), np.where(np.isfinite(R), R, 0.0)
    gross, net, turn, drift = np.empty(n), np.empty(n), np.empty(n), np.zeros(W.shape[1])
    for w in range(n):
        if w == 0 or seg[w] != seg[w - 1]:
            drift = np.zeros(W.shape[1])
        traded = np.abs(W[w] - drift).sum()
        v = W[w] * (1 + R0[w])
        out = v[sold[w]].sum()
        total = v.sum() + 1 - W[w].sum()
        gross[w], net[w] = total - 1, (1 - side * traded) * (total - side * out) - 1
        drift = np.where(sold[w], 0.0, v) / total                   # after price moves, before fees (study 015's method)
        turn[w] = traded + out
        if w == n - 1 or seg[w + 1] != seg[w]:
            net[w] = (1 + net[w]) * (1 - side * drift.sum()) - 1
            turn[w] += drift.sum()
    return {"gross": gross, "net": net, "turnover": turn}


# ---------------------------------------------------------------- statistics
def market_fit(r: np.ndarray, rb: np.ndarray) -> tuple[float, float, float]:
    """r = a + b x basket, Newey-West: (a, b, se of a)."""
    b, se = _fit(nw_ols, r, np.column_stack([np.ones(len(r)), rb]), NW_LAGS)
    return float(b[0]), float(b[1]), float(se[0])


def gain(net: np.ndarray, gross: np.ndarray, rb: np.ndarray, m: np.ndarray | None = None) -> float:
    """G = mean return after costs - b x the basket's mean return, with b fitted on returns before costs in the same weeks."""
    if m is not None:
        net, gross, rb = net[m], gross[m], rb[m]
    return float(net.mean() - market_fit(gross, rb)[1] * rb.mean()) if len(rb) else float("nan")


def contributions(W: np.ndarray, R: np.ndarray, rb: np.ndarray, b: float) -> np.ndarray:
    """Per coin: what it added beyond the market, per week, over all evaluated weeks (before costs)."""
    return np.where(np.isfinite(R), W * (np.where(np.isfinite(R), R, 0.0) - b * rb[:, None]), 0.0).mean(axis=0)


def verdict(r: dict) -> tuple[str, str | None]:
    if r["degenerate"]:
        return "DEGENERATE", None
    if all(r[c] for c in "SCBKM"):
        return "SUPPORTED", None
    return "FAIL", "too small to matter" if r["a"] + Z_CRIT * r["se"] < SMALL else "not settled"


def score(S1: np.ndarray, S2: np.ndarray, Q: np.ndarray, R: np.ndarray, sold: np.ndarray, block_edges=BLOCK_EDGES,
          min_weeks: int = MIN_WEEKS) -> dict:
    """Both hypotheses with every criterion and verdict of the protocol. Arrays only; no data access.
    S1, S2: signals (NaN outside the qualifying coins); Q: qualifying coins; R, sold: outcomes. Shapes (weeks, coins)."""
    evaluated = np.nonzero(Q.sum(axis=1) >= MIN_UNIVERSE)[0]
    seg = np.cumsum(np.diff(evaluated, prepend=evaluated[:1]) > 1)
    block = np.searchsorted(np.asarray(block_edges), evaluated, side="right")
    R, sold = R[evaluated], sold[evaluated]
    elig = [np.nonzero(q)[0] for q in Q[evaluated]]
    rb = simulate(targets(elig, R), R, sold, seg, 0.0)["gross"]
    res = {"evaluated": evaluated, "seg": seg, "block": block, "elig": elig, "rb": rb, "R": R, "sold": sold}
    for h, S, lowest in (("H1", S1, False), ("H2", S2, True)):
        picks = [pick(x, HOLD, lowest) for x in S[evaluated]]
        W = targets(picks, R, HOLD)
        sim, hard = simulate(W, R, sold, seg, SIDE), simulate(W, R, sold, seg, SIDE_HARD)
        g, net = sim["gross"], sim["net"]
        a, b, se = market_fit(g, rb)
        c = contributions(W, R, rb, b)
        changed, steps = seg_changes(picks, seg)
        G, G_hard = gain(net, g, rb), gain(hard["net"], g, rb)
        by = [gain(net, g, rb, block == k) for k in range(len(block_edges) + 1)]
        late = gain(net, g, rb, block > 0)
        held = {i for w, p in enumerate(picks) for i in p if W[w, i] > 0}
        unchanged = 1 - changed / steps if steps else 1.0
        r = {"a": a, "b": b, "se": se, "t": a / se if se > 0 else float("nan"), "n_weeks": len(rb),
             "a_upper_95": a + Z_CRIT * se, "G": G, "G_at_30bp": G_hard, "G_by_block": by, "G_blocks_2_3": late,
             "best_coin": int(np.argmax(c)), "best_coin_adds": float(c.max()), "G_without_best_coin": G - float(c.max()),
             "compounded_net_return": float(np.prod(1 + net) - 1), "coins_held": len(held), "picks_unchanged_share": unchanged,
             "C": bool(G > 0 and G_hard > 0), "B": bool(sum(v > 0 for v in by) >= 2 and late > 0),
             "K": bool(G - c.max() > 0), "M": bool(np.prod(1 + net) > 1),
             "degenerate": bool(len(rb) < min_weeks or len(held) < MIN_COINS or (h == "H1" and unchanged > MAX_UNCHANGED)),
             "mean_turnover_per_week": float(sim["turnover"].mean()),
             "_": {"picks": picks, "W": W, "gross": g, "net": net, "net_hard": hard["net"], "c": c, "turnover": sim["turnover"]}}
        r["p_one_sided"] = _p(r["t"], True)
        res[h] = r
    sig = holm({h: res[h]["p_one_sided"] for h in HYP if not res[h]["degenerate"]}, ALPHA)
    for h in HYP:
        res[h]["S"] = bool(res[h]["a"] > 0 and sig.get(h, False))
        res[h]["verdict"], res[h]["label"] = verdict(res[h])
    return res


# ---------------------------------------------------------------- evaluation
def evaluate(d: Daily, first_ms: int = FIRST_MS, n_weeks: int = N_WEEKS, block_edges=BLOCK_EDGES, min_weeks: int = MIN_WEEKS,
             n_random: int = N_RANDOM, seed: int = SEED) -> dict:
    s, mon = series(d), monday_index(d, first_ms, n_weeks)
    S1, S2, Q = (np.array(x) for x in zip(*(signals(d, s, int(m) - 1) for m in mon[:-1])))
    if not Q.any():
        raise ValueError("no coin ever qualifies")
    use = np.nonzero(Q.any(axis=0))[0]                                   # coins that qualify at least once, in ticker order
    names = [d.symbols[i] for i in use]
    S1, S2, Q = S1[:, use], S2[:, use], Q[:, use]

    def out(**kw):
        R, sold = outcomes(d, s, mon, **kw)
        return R[:, use], sold[:, use]
    R, sold = out()
    res = score(S1, S2, Q, R, sold, block_edges, min_weeks)
    mondays = first_ms + WEEK_MS * np.arange(n_weeks, dtype="int64")
    hyp = {h: {k: v for k, v in res[h].items() if k != "_"} | {"best_coin": names[res[h]["best_coin"]]} for h in HYP}
    summary = {"hypotheses": hyp, "weeks": n_weeks, "weeks_evaluated": len(res["rb"]), "pairs": len(d.symbols),
               "pairs_that_ever_qualified": len(names), "first_decision": str(_ts(mondays[0])),
               "last_decision": str(_ts(mondays[-1])), "last_week_ends": str(_ts(mondays[-1] + WEEK_MS)),
               "descriptive": descriptive(res, names, mondays, Q, n_random, seed,
                                          {"one_day_later": out(late=True), "exit_penalty_0": out(haircut=0.0),
                                           "exit_penalty_50pct": out(haircut=0.5)}, (S1, S2, Q), block_edges, min_weeks)}
    e = res["evaluated"]
    nan = np.full(n_weeks, np.nan)

    def full(x):
        y = nan.copy()
        y[e] = x
        return y
    weekly = pd.DataFrame({"decision": pd.to_datetime(mondays, unit="ms"), "qualifying": Q.sum(axis=1),
                           "basket_return": full(res["rb"])})
    for h in HYP:
        x, coins = res[h]["_"], [""] * n_weeks
        for w, p in zip(e, x["picks"]):
            coins[w] = "+".join(names[i] for i in p)
        weekly[f"{h}_coins"] = coins
        for k in ("gross", "net", "net_hard", "turnover"):
            weekly[f"{h}_{k}"] = full(x[k])
    weekly["universe"] = ["+".join(names[i] for i in np.nonzero(q)[0]) for q in Q]
    by_coin = pd.DataFrame({"pair": names, "weeks_qualifying": Q.sum(axis=0),
                            **{f"{h}_weeks_held": (res[h]["_"]["W"] > 0).sum(axis=0) for h in HYP},
                            **{f"{h}_added_per_week": res[h]["_"]["c"] for h in HYP}})
    return {"summary": summary, "weekly": weekly, "by_coin": by_coin}


def drawdown(r: np.ndarray) -> float:
    eq = np.concatenate([[1.0], np.cumprod(1 + r)])
    return float(np.max(1 - eq / np.maximum.accumulate(eq)))


def break_even(W, R, sold, seg, gross, rb) -> float | None:
    """Cost per side (bp) at which G reaches zero; None if G is not positive even without costs; 1000 means 1000 or more."""
    def g(bp):
        return gain(simulate(W, R, sold, seg, bp / 1e4)["net"], gross, rb)
    lo, hi = 0.0, 1000.0
    if g(lo) <= 0:
        return None
    if g(hi) > 0:
        return hi
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if g(mid) > 0 else (lo, mid)
    return round(lo, 2)


def descriptive(res, names, mondays, Q, n_random, seed, variants, sig, block_edges, min_weeks) -> dict:
    e, seg, block, rb, R, sold = (res[k] for k in ("evaluated", "seg", "block", "rb", "R", "sold"))
    years = pd.to_datetime(mondays[e], unit="ms").year.to_numpy()
    counts, every = Q.sum(axis=1), pd.to_datetime(mondays, unit="ms").year.to_numpy()
    out: dict = {"basket": {"compounded_return": float(np.prod(1 + rb) - 1), "mean_weekly_return": float(rb.mean()),
                            "worst_drawdown": drawdown(rb), "sold_mid_week": int((sold & (targets(res["elig"], R) > 0)).sum())},
                 "qualifying_coins_per_week": {"min": int(counts.min()), "median": float(np.median(counts)), "max": int(counts.max()),
                                               "weeks_below_30": int((counts < UNIVERSE).sum()),
                                               "by_year": {int(y): float(counts[every == y].mean()) for y in np.unique(every)}}}
    alt = {k: score(*sig, *v, block_edges, min_weeks) for k, v in variants.items()}
    for h in HYP:
        r, x = res[h], res[h]["_"]
        net, g, W = x["net"], x["gross"], x["W"]

        def group(m):
            return {"weeks": int(m.sum()), "G": gain(net, g, rb, m) if m.sum() > 3 else None,
                    "compounded_net_return": float(np.prod(1 + net[m]) - 1), "basket_compounded_return": float(np.prod(1 + rb[m]) - 1)}
        rng = np.random.default_rng(seed)
        rand = np.empty(n_random)
        for i in range(n_random):
            q = simulate(targets(random_picks(x["picks"], res["elig"], seg, rng), R, HOLD), R, sold, seg, SIDE)
            rand[i] = gain(q["net"], q["gross"], rb)
        u, order = np.sort(net - r["b"] * rb), np.argsort(-x["c"], kind="stable")
        weeks_held = (W > 0).sum(axis=0)
        coin = [{"pair": names[i], "weeks_held": int(weeks_held[i]), "added_per_week": float(x["c"][i])} for i in order if weeks_held[i]]
        out[h] = {
            "by_block": {f"block_{k + 1}": group(block == k) for k in range(len(block_edges) + 1)},
            "by_year": {int(y): group(years == y) for y in np.unique(years)},
            "break_even_cost_bp_per_side": break_even(W, R, sold, seg, g, rb),
            "mean_net_return_minus_basket": float((net - rb).mean()), "criteria_failed": [c for c in "SCBKM" if not r[c]],
            "compounded_gross_return": float(np.prod(1 + g) - 1), "mean_net_weekly_return": float(net.mean()),
            "worst_drawdown": drawdown(net), "weekly_sd_beyond_market": float((g - r["b"] * rb).std(ddof=1)),
            "coins_that_added_most": coin[:10], "coins_that_cost_most": coin[::-1][:10],
            "G_without_5_best_weeks": float(u[:-5].mean()), "G_without_10_best_weeks": float(u[:-10].mean()),
            "percentile_of_random_picks": float((rand < r["G"]).mean() * 100), "random_mean_G": float(rand.mean()),
            "random_p95_G": float(np.percentile(rand, 95)), "sold_mid_week": int((sold & (W > 0)).sum()),
            "picks_not_trading_on_monday": int(sum((W[w, p] == 0).sum() for w, p in enumerate(x["picks"]))),
            **{k: {n: v[h][n] for n in ("a", "t", "G", "compounded_net_return")} for k, v in alt.items()}}
    return out


# ---------------------------------------------------------------- data check (counts only)
def check_counts(d: Daily) -> dict:
    """Counts of candles, gaps and breaks, and the days to look at by hand (Amendment 1). Reports no return, signal or ranking."""
    s = series(d)
    has = np.isfinite(d.close)
    first, last = has.argmax(axis=0), len(has) - 1 - has[::-1].argmax(axis=0)
    inside = (np.arange(len(has))[:, None] >= first) & (np.arange(len(has))[:, None] <= last) & has.any(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        jump = np.zeros_like(has)
        jump[1:] = s.valid[1:] & s.valid[:-1] & ~s.cont[1:]
    v, both = s.valid, s.valid[:-2] & s.valid[2:]
    gone, around = (both & ~v[1:-1]).sum(axis=1), np.maximum(both.sum(axis=1), 1)
    faults = [int(t) + 1 for t in np.nonzero(gone > 0.5 * around)[0]]
    worst = [int(t) for t in np.argsort(-gone, kind="stable")[:10] if gone[t]]
    n = v.sum(axis=1)                             # also catches a fault that lasts more than one day
    faults += [int(t) + 1 for t in np.nonzero(n[1:] < 0.5 * n[:-1])[0] if n[t] >= 20]
    with np.errstate(invalid="ignore", divide="ignore"):
        move = d.close / d.open
    wild = s.cont & ((move > DAY_MOVE) | (move < 1 / DAY_MOVE))
    stops = np.zeros_like(v)                      # last valid day before at least one day without a valid candle
    stops[:-1] = v[:-1] & ~v[1:]
    back = np.zeros_like(v)                       # ... and valid again within a week
    for k in range(2, HOLE_DAYS + 2):
        back[:-k] |= stops[:-k] & v[k:]
    ended, returned = stops.sum(axis=1), back.sum(axis=1)
    faults += [int(t) + 1 for t in np.nonzero(returned >= HOLE_PAIRS)[0]]
    most = [int(t) for t in np.argsort(-ended, kind="stable")[:10] if ended[t]]
    return {"pairs": len(d.symbols), "days": len(d.day), "first_day": str(_ts(d.day[0]).date()), "last_day": str(_ts(d.day[-1]).date()),
            "candles": int(has.sum()), "pairs_without_candles": int((~has.any(axis=0)).sum()),
            "missing_days_inside": int((inside & ~has).sum()), "pairs_with_missing_days": int((inside & ~has).any(axis=0).sum()),
            "invalid_candles": int((has & ~v).sum()), "zero_volume_candles": int((has & ~(np.nan_to_num(d.qv) > 0)).sum()),
            "jump_breaks": int(jump.sum()), "jumps": [f"{d.symbols[a]} {_ts(d.day[t]).date()}" for t, a in zip(*np.nonzero(jump))],
            "series": int((v & ~s.cont).sum()), "pairs_trading_on_last_day": int(v[-1].sum()),
            "days_with_most_one_day_gaps": [f"{_ts(d.day[t + 1]).date()}: {gone[t]} of {around[t]} pairs" for t in worst],
            "days_after_which_most_pairs_stop": [f"{_ts(d.day[t]).date()}: {ended[t]} pairs, {returned[t]} back within a week" for t in most],
            "days_moving_more_than_5x": [f"{d.symbols[a]} {_ts(d.day[t]).date()}" for t, a in zip(*np.nonzero(wild))],
            "unit_change_days_set_by_hand": [f"{p} {x}" for p, x in UNIT_DAYS],
            "archive_wide_gap_days": sorted({str(_ts(d.day[t]).date()) for t in faults})}


def load() -> Daily:
    d = load_daily(DATASET, PAIRS)
    assert _ts(d.day[0]) == _ts(_ms("2020-01-01")) and _ts(d.day[-1]) == _ts(_ms("2026-11-30"))
    return d


def check() -> dict:
    c = check_counts(load())
    _log(json.dumps(c, indent=1))
    return c


# ---------------------------------------------------------------- run once
def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 019 has already been run; it is run once only")
    d = load()
    counts = check_counts(d)
    if counts["archive_wide_gap_days"]:
        raise SystemExit(f"archive-wide gaps {counts['archive_wide_gap_days']}: the protocol needs an amendment first")
    r = evaluate(d)
    s = r["summary"] | {"data": counts, "fingerprints": {DATASET: fingerprint(DATASET)}, "seed": SEED, "n_random": N_RANDOM,
                        "side_cost_bps": [SIDE * 1e4, SIDE_HARD * 1e4], "protocol": "reports/study_019_protocol.md",
                        "pairs_file": "reports/study_019_pairs.csv",
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    text = json.dumps(s, indent=2, default=_json)
    OUT.mkdir(parents=True, exist_ok=True)
    r["weekly"].to_csv(OUT / "weekly.csv", index=False)
    r["by_coin"].to_csv(OUT / "by_coin.csv", index=False)
    tmp = OUT / "summary.json.tmp"                # last and in one step: the run-once guard looks at summary.json
    tmp.write_text(text)
    os.replace(tmp, OUT / "summary.json")
    _log(json.dumps(s["hypotheses"], default=_json, indent=1))


if __name__ == "__main__":
    {"run": run, "check": check}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
