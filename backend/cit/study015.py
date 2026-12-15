"""Study 015 runner — implements reports/study_015_protocol.md exactly.

    python -m cit.study015 run     # once only; refuses a second run

Four fixed weekly hypotheses on Binance data from 2021-01-04 to 2024-09-16 that no earlier study used:
H1 funding crowding (cross-section), H2 funding crowding (market timing), H3 56-day trend (time
series), H4 28-day cross-sectional momentum. Holm over the non-degenerate ones; economic criteria
net of 26 bp round trips; a GUARDIAN backtest is reported alongside (not a criterion).
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from math import erf, sqrt

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .config import ROOT, Config, load_config
from .data.store import Panel, load_panel
from .funding import funding_fingerprint, load_funding
from .study009 import clustered_ols
from .study011 import holm

OUT = ROOT / "reports" / "study_015"
SPOT = {"dataset": "history_2020", "start_date": "2020-09-20", "end_date": "2024-09-20"}
FUNDING = "history_2020"
FIRST_MS = 1_609_718_400_000          # Monday 2021-01-04 00:00 UTC, first decision
N_WEEKS = 193                         # last decision Monday 2024-09-09; last week ends 2024-09-16

DAY_MS, WEEK_MS = 86_400_000, 7 * 86_400_000
DAY, WEEK = 288, 2016                 # 5m bars
SIG_BACK, FILL_FWD = 12, 288          # signal price up to 1 h back; fill price up to 1 day ahead
L_H3, L_H4, PAIR = 56, 28, 2
CROWD_Q, PCT_PREV = 0.80, 52
NW_LAGS, SEED, N_RANDOM = 4, 15, 1000
YEARS = (2021, 2022, 2023, 2024)
HYP = ("H1", "H2", "H3", "H4")


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def phi(x: float) -> float:
    return 0.5 * (1 + erf(x / sqrt(2)))


# ---------------------------------------------------------------- prices, signals, outcomes
def decision_bars(ts: np.ndarray, first_ms: int, n_weeks: int) -> np.ndarray:
    """Bar indices of the n_weeks decision Mondays plus the Monday that ends the last week."""
    i0 = int(np.searchsorted(ts, first_ms))
    if i0 >= len(ts) or ts[i0] != first_ms:
        raise ValueError("first decision bar missing from the panel grid")
    idx = i0 + WEEK * np.arange(n_weeks + 1)
    if idx[-1] + 1 + FILL_FWD >= len(ts):
        raise ValueError("panel ends before the last holding week")
    if idx[0] - DAY * L_H3 - SIG_BACK < 0:
        raise ValueError("panel starts too late for the 56-day lookback")
    assert (ts[idx] == first_ms + WEEK_MS * np.arange(n_weeks + 1)).all()
    return idx


def last_valid(x: np.ndarray, t: int, back: int) -> np.ndarray:
    """Per asset: the last finite value of x in bars [t - back, t]; NaN if none. Uses bars <= t only."""
    w = x[max(0, t - back):t + 1]
    out = np.full(x.shape[1], np.nan)
    for a in range(x.shape[1]):
        ok = np.nonzero(np.isfinite(w[:, a]))[0]
        if len(ok):
            out[a] = w[ok[-1], a]
    return out


def first_valid(x: np.ndarray, t: int, fwd: int) -> np.ndarray:
    """Per asset: the first finite value of x in bars [t, t + fwd]; NaN if none."""
    w = x[t:min(len(x), t + fwd + 1)]
    out = np.full(x.shape[1], np.nan)
    for a in range(x.shape[1]):
        ok = np.nonzero(np.isfinite(w[:, a]))[0]
        if len(ok):
            out[a] = w[ok[0], a]
    return out


def weekly_outcomes(panel: Panel, dec: np.ndarray) -> np.ndarray:
    """y (W, A): log return from the fill at the open of t_w + 1 to the fill at the open of t_{w+1} + 1."""
    fills = np.array([first_valid(panel.open, int(t) + 1, FILL_FWD) for t in dec])
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.log(fills[1:] / fills[:-1])


def trend(panel: Panel, dec: np.ndarray, L: int) -> np.ndarray:
    """trend_L (W, A) = ln C(t) - ln C(t - 288 L) at each decision bar (signal prices, causal)."""
    now = np.array([last_valid(panel.close, int(t), SIG_BACK) for t in dec[:-1]])
    past = np.array([last_valid(panel.close, int(t) - DAY * L, SIG_BACK) for t in dec[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.log(now / past)


def f7_at(funding: dict, assets: list[str], open_ms: np.ndarray) -> np.ndarray:
    """F7 (len(open_ms), A): sum of funding rates with time in [open - 7 d, open). NaN when the asset's
    first print is after open - 7 d or the window is empty."""
    out = np.full((len(open_ms), len(assets)), np.nan)
    for j, a in enumerate(assets):
        times, rates = funding.get(a, (np.array([], "int64"), np.array([])))
        if not len(times):
            continue
        cs = np.concatenate([[0.0], np.cumsum(rates)])
        lo = np.searchsorted(times, open_ms - WEEK_MS, side="left")
        hi = np.searchsorted(times, open_ms, side="left")
        ok = (times[0] <= open_ms - WEEK_MS) & (hi > lo)
        out[ok, j] = (cs[hi] - cs[lo])[ok]
    return out


def crowding(funding: dict, assets: list[str], first_ms: int, n_weeks: int):
    """FB on the 52 warm-up Mondays and the n_weeks decision Mondays; pctFB and crowded for the latter."""
    mondays = first_ms + WEEK_MS * np.arange(-PCT_PREV, n_weeks)
    f7 = f7_at(funding, assets, mondays)
    with np.errstate(invalid="ignore"):
        fb = np.where(np.isfinite(f7).any(axis=1), np.nanmean(np.where(np.isfinite(f7), f7, np.nan), axis=1), np.nan)
    pct = np.full(n_weeks, np.nan)
    for i in range(n_weeks):
        prev, cur = fb[i:i + PCT_PREV], fb[i + PCT_PREV]
        if np.isfinite(cur) and np.isfinite(prev).all():
            pct[i] = float((prev < cur).mean())
    return f7[PCT_PREV:], fb[PCT_PREV:], pct


def pick(score: np.ndarray, k: int, lowest: bool) -> list[int]:
    """The k eligible (finite) assets with the lowest/highest score; ties go to the earlier asset."""
    ok = np.nonzero(np.isfinite(score))[0]
    order = ok[np.argsort(score[ok] if lowest else -score[ok], kind="stable")]
    return [int(a) for a in order[:k]]


# ---------------------------------------------------------------- statistics
def nw_ols(y: np.ndarray, X: np.ndarray, lags: int = NW_LAGS) -> tuple[np.ndarray, np.ndarray]:
    """OLS with Newey-West (Bartlett) standard errors, small-sample factor N / (N - K)."""
    N, K = X.shape
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ (X.T @ y)
    u = X * (y - X @ beta)[:, None]
    S = u.T @ u
    for l in range(1, min(lags, N - 1) + 1):
        G = u[l:].T @ u[:-l]
        S += (1 - l / (lags + 1)) * (G + G.T)
    V = XtX_inv @ S @ XtX_inv * N / (N - K)
    return beta, np.sqrt(np.diag(V))


def _fit(fn, y, X, *a):
    """(beta, se) or NaNs when the design cannot be estimated (a signal that never varies)."""
    if len(y) <= X.shape[1] or np.linalg.matrix_rank(X) < X.shape[1]:
        return np.full(X.shape[1], np.nan), np.full(X.shape[1], np.nan)
    return fn(y, X, *a)


def _p(t: float, upper: bool) -> float:
    return 1.0 if not np.isfinite(t) else (1 - phi(t) if upper else phi(t))


def sharpe(r: np.ndarray) -> float:
    r = r[np.isfinite(r)]
    sd = r.std(ddof=1) if len(r) > 1 else 0.0
    return float(r.mean() / sd * sqrt(52)) if sd > 0 else float("nan")


# ---------------------------------------------------------------- unit-level weekly strategy
def simulate(Wt: np.ndarray, Y: np.ndarray, side: float) -> dict:
    """Weekly strategy with target weights Wt (W, A) (rest in cash at 0 %). Cost each Monday:
    side x sum |w_new - w_drifted|; the final exit cost is charged to the last week."""
    W, A = Wt.shape
    drift = np.zeros(A)
    r_net, r_gross, turn = np.empty(W), np.empty(W), np.empty(W)
    held_missing = 0
    for w in range(W):
        tgt = Wt[w]
        turn[w] = np.abs(tgt - drift).sum()
        cost = side * turn[w]
        fin = np.isfinite(Y[w])
        held_missing += int(((tgt > 0) & ~fin).sum())
        v = tgt * np.where(fin, np.exp(np.where(fin, Y[w], 0.0)), 1.0)   # missing outcome: counted, 0 %
        total = v.sum() + (1 - tgt.sum())
        r_gross[w] = total - 1
        r_net[w] = (1 - cost) * total - 1
        drift = v / total
    exit_cost = side * drift.sum()
    r_net[-1] = (1 + r_net[-1]) * (1 - exit_cost) - 1
    return {"r_net": r_net, "r_gross": r_gross, "turnover": turn, "held_missing": held_missing,
            "final_exit_cost": exit_cost}


def basket_returns(Y: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        return np.nanmean(np.exp(Y) - 1, axis=1)


def e2_value(h: str, r_net: np.ndarray, r_basket: np.ndarray) -> float:
    if h in ("H1", "H4"):
        return float(np.nanmean(np.log1p(r_net) - np.log1p(r_basket)))
    return sharpe(r_net) - sharpe(r_basket)


def weights_pairs(picks: list[list[int]], A: int) -> np.ndarray:
    Wt = np.zeros((len(picks), A))
    for w, p in enumerate(picks):
        Wt[w, p] = 1.0 / PAIR
    return Wt


def random_e2(h: str, Y: np.ndarray, r_basket: np.ndarray, side: float, n: int, seed: int, *,
              eligible=None, n_cash: int = 0, h3_elig=None, h3_cash=None) -> np.ndarray:
    """E2 values of n random strategies with the same structure as hypothesis h."""
    rng = np.random.default_rng(seed)
    W, A = Y.shape
    out = np.empty(n)
    for i in range(n):
        Wt = np.zeros((W, A))
        if h in ("H1", "H4"):
            for w in range(W):
                el = eligible[w]
                if len(el):
                    Wt[w, rng.choice(el, size=min(PAIR, len(el)), replace=False)] = 1.0 / PAIR
        elif h == "H2":
            Wt[:] = 1.0 / A
            Wt[rng.choice(W, size=n_cash, replace=False)] = 0.0
        else:  # H3
            for a in range(A):
                el = np.nonzero(h3_elig[:, a])[0]
                Wt[el, a] = 1.0 / A
                if h3_cash[a]:
                    Wt[rng.choice(el, size=h3_cash[a], replace=False), a] = 0.0
        out[i] = e2_value(h, simulate(Wt, Y, side)["r_net"], r_basket)
    return out


# ---------------------------------------------------------------- evaluation
def evaluate(panel: Panel, funding: dict, first_ms: int = FIRST_MS, n_weeks: int = N_WEEKS, side_bps: float = 13.0,
             n_random: int = N_RANDOM, seed: int = SEED, cfg: Config | None = None, guardian: bool = True) -> dict:
    assets, A = panel.assets, len(panel.assets)
    side = side_bps / 1e4
    dec = decision_bars(panel.ts, first_ms, n_weeks)
    W = n_weeks
    Y = weekly_outcomes(panel, dec)
    with np.errstate(invalid="ignore"):
        E = Y - np.nanmean(Y, axis=1, keepdims=True)
    T56, T28 = trend(panel, dec, L_H3), trend(panel, dec, L_H4)
    F7, FB, pctFB = crowding(funding, assets, first_ms, n_weeks)
    crowded = np.where(np.isfinite(pctFB), pctFB >= CROWD_Q, False)
    years = pd.to_datetime(panel.ts[dec[:-1]], unit="ms").year.to_numpy()
    rb = basket_returns(Y)

    res: dict = {}
    picks = {"H1": [pick(F7[w], PAIR, lowest=True) for w in range(W)],
             "H4": [pick(T28[w], PAIR, lowest=False) for w in range(W)]}

    # H1, H4: mean weekly excess of the held pair (Newey-West)
    for h in ("H1", "H4"):
        x = np.array([np.nanmean(E[w, p]) if len(p) and np.isfinite(E[w, p]).any() else np.nan
                      for w, p in enumerate(picks[h])])
        ok = np.isfinite(x)
        b, se = _fit(nw_ols, x[ok], np.ones((ok.sum(), 1)))
        t = float(b[0] / se[0]) if se[0] > 0 else float("nan")
        changes = np.mean([set(picks[h][w]) != set(picks[h][w - 1]) for w in range(1, W)])
        res[h] = {"stat": "mean weekly excess of the pair", "estimate": float(b[0]), "se": float(se[0]),
                  "t": t, "p_one_sided": _p(t, True), "n_weeks": int(ok.sum()),
                  "pair_change_share": float(changes), "degenerate": bool(changes < 0.10), "x": x}
        res[h]["Wt"] = weights_pairs(picks[h], A)
        res[h]["eligible"] = [np.nonzero(np.isfinite(F7[w] if h == "H1" else T28[w]))[0] for w in range(W)]

    # H2: basket log return on the crowded indicator (Newey-West), d < 0 predicted
    yb = np.nanmean(Y, axis=1)
    ok = np.isfinite(yb) & np.isfinite(pctFB)
    X = np.column_stack([np.ones(ok.sum()), crowded[ok].astype(float)])
    b, se = _fit(nw_ols, yb[ok], X)
    t = float(b[1] / se[1]) if se[1] > 0 else float("nan")
    share = float(crowded[ok].mean())
    Wt2 = np.where(crowded[:, None], 0.0, 1.0 / A) * np.ones((W, A))
    res["H2"] = {"stat": "d: basket log return in crowded weeks minus other weeks", "estimate": float(b[1]),
                 "se": float(se[1]), "t": t, "p_one_sided": _p(t, False),
                 "n_weeks": int(ok.sum()), "crowded_weeks": int(crowded[ok].sum()), "crowded_share": share,
                 "pct_missing_weeks": int((~np.isfinite(pctFB)).sum()),
                 "degenerate": bool(share < 0.10 or share > 0.50), "Wt": Wt2}

    # H3: pooled OLS, asset intercepts, CR1 clustered by week
    s = np.where(T56 > 0, 1.0, -1.0)
    okm = np.isfinite(T56) & np.isfinite(Y)
    ww, aa = np.nonzero(okm)
    X = np.zeros((len(ww), A + 1))
    X[np.arange(len(ww)), aa] = 1.0
    X[:, A] = s[ww, aa]
    b, se = _fit(clustered_ols, Y[ww, aa], X, ww)
    t = float(b[A] / se[A]) if se[A] > 0 else float("nan")
    cash_share = float((T56[np.isfinite(T56)] <= 0).mean())
    Wt3 = np.where(np.isfinite(T56) & (T56 > 0), 1.0 / A, 0.0)
    res["H3"] = {"stat": "beta of weekly log return on sign(trend_56)", "estimate": float(b[A]), "se": float(se[A]),
                 "t": t, "p_one_sided": _p(t, True), "n_obs": int(len(ww)),
                 "n_week_clusters": int(len(np.unique(ww))), "cash_share": cash_share,
                 "degenerate": bool(cash_share < 0.15 or cash_share > 0.85), "Wt": Wt3}

    # Holm over the non-degenerate hypotheses; S = predicted sign and Holm-significant
    sig = holm({h: res[h]["p_one_sided"] for h in HYP if not res[h]["degenerate"]})
    for h in HYP:
        sign_ok = res[h]["estimate"] < 0 if h == "H2" else res[h]["estimate"] > 0
        res[h]["holm_significant"] = bool(sig.get(h, False))
        res[h]["S"] = bool(sign_ok and sig.get(h, False))

    # Economic criteria on the unit-level weekly strategy
    rng_seed = {h: seed for h in HYP}                     # protocol: seed 15 (a fresh generator per hypothesis)
    for h in HYP:
        sim = simulate(res[h]["Wt"], Y, side)
        r = sim["r_net"]
        cum = float(np.log1p(r).sum())
        e2 = e2_value(h, r, rb)
        blocks = {int(y): e2_value(h, r[years == y], rb[years == y]) for y in YEARS if (years == y).sum() > 2}
        kw = {}
        if h in ("H1", "H4"):
            kw["eligible"] = res[h]["eligible"]
        elif h == "H2":
            kw["n_cash"] = int(crowded.sum())
        else:
            elig = np.isfinite(T56)
            kw["h3_elig"], kw["h3_cash"] = elig, [int((elig[:, a] & (T56[:, a] <= 0)).sum()) for a in range(A)]
        rand = random_e2(h, Y, rb, side, n_random, rng_seed[h], **kw)
        p95 = float(np.percentile(rand, 95))
        res[h].update({
            "E1_net_cum_log_return": cum, "E1": cum > 0,
            "E2_value": e2, "E2": e2 > 0,
            "E2_definition": "mean weekly ln(1+r_net) - ln(1+r_basket)" if h in ("H1", "H4")
            else "net Sharpe minus basket Sharpe (annualised)",
            "E3_by_year": blocks, "E3": sum(v > 0 for v in blocks.values()) >= 3,
            "E4_random_p95": p95, "E4_random_mean": float(rand.mean()),
            "E4_percentile": float((rand < e2).mean() * 100), "E4": e2 > p95,
            "net_sharpe": sharpe(r), "basket_sharpe": sharpe(rb),
            "gross_cum_log_return": float(np.log1p(sim["r_gross"]).sum()),
            "mean_turnover_per_week": float(sim["turnover"].mean()), "held_missing_outcomes": sim["held_missing"],
            "costs_paid_log": float(np.log1p(sim["r_gross"]).sum() - cum),
        })
        res[h]["r_net"] = r
        passed = res[h]["S"] and res[h]["E1"] and res[h]["E2"] and res[h]["E3"] and res[h]["E4"]
        res[h]["verdict"] = "DEGENERATE" if res[h]["degenerate"] else ("PASS" if passed else "FAIL")

    out = {"hypotheses": {h: {k: v for k, v in res[h].items() if k not in ("x", "Wt", "eligible", "r_net")}
                          for h in HYP},
           "basket": {"cum_log_return": float(np.log1p(rb).sum()), "sharpe": sharpe(rb)},
           "weeks": W, "first_decision": str(pd.Timestamp(int(panel.ts[dec[0]]), unit="ms")),
           "last_decision": str(pd.Timestamp(int(panel.ts[dec[-2]]), unit="ms")),
           "last_week_ends": str(pd.Timestamp(int(panel.ts[dec[-1]]), unit="ms")),
           "missing": {"outcomes": int((~np.isfinite(Y)).sum()), "trend56": int((~np.isfinite(T56)).sum()),
                       "trend28": int((~np.isfinite(T28)).sum()), "f7": int((~np.isfinite(F7)).sum())},
           "descriptive": descriptive(res, picks, Y, E, T56, F7, FB, crowded, yb, years, assets)}
    weekly = pd.DataFrame({"decision": pd.to_datetime(panel.ts[dec[:-1]], unit="ms"), "basket_return": rb,
                           "FB": FB, "pctFB": pctFB, "crowded": crowded,
                           "H1_pair": ["+".join(assets[a] for a in p) for p in picks["H1"]], "H1_x": res["H1"]["x"],
                           "H4_pair": ["+".join(assets[a] for a in p) for p in picks["H4"]], "H4_x": res["H4"]["x"],
                           **{f"{h}_r_net": res[h]["r_net"] for h in HYP}})
    if guardian:
        cfg = cfg or load_config(overrides={"data": SPOT})
        out["guardian_backtest"] = guardian_backtests(panel, dec, picks, T56, crowded, F7, T28, cfg)
        fills = np.array([first_valid(panel.open, int(t) + 1, FILL_FWD) for t in (dec[0], dec[-1])])
        out["guardian_backtest"]["buy_and_hold_reference_usd"] = float(
            cfg.execution.starting_capital * (np.nanmean(fills[1] / fills[0]) - 1))
    return {"summary": out, "weekly": weekly}


def descriptive(res, picks, Y, E, T56, F7, FB, crowded, yb, years, assets) -> dict:
    d: dict = {"by_year": {}, "by_asset": {}, "funding_f7_bp_quantiles": {}}
    for y in YEARS:
        m = years == y
        if not m.any():
            continue
        s = np.where(T56[m] > 0, 1, -1)
        ym = Y[m]
        ok = np.isfinite(ym) & np.isfinite(T56[m])
        d["by_year"][y] = {
            "weeks": int(m.sum()),
            "H1_mean_excess": float(np.nanmean(res["H1"]["x"][m])), "H4_mean_excess": float(np.nanmean(res["H4"]["x"][m])),
            "H2_crowded_weeks": int(crowded[m].sum()),
            "H2_basket_logret_crowded": float(np.nanmean(yb[m][crowded[m]])) if crowded[m].any() else None,
            "H2_basket_logret_other": float(np.nanmean(yb[m][~crowded[m]])) if (~crowded[m]).any() else None,
            "H3_mean_y_trend_up": float(ym[ok & (s > 0)].mean()) if (ok & (s > 0)).any() else None,
            "H3_mean_y_trend_down": float(ym[ok & (s < 0)].mean()) if (ok & (s < 0)).any() else None,
        }
    for j, a in enumerate(assets):
        held = {h: [w for w, p in enumerate(picks[h]) if j in p] for h in ("H1", "H4")}
        ok = np.isfinite(Y[:, j]) & np.isfinite(T56[:, j])
        up, dn = ok & (T56[:, j] > 0), ok & (T56[:, j] <= 0)
        d["by_asset"][a] = {
            **{f"{h}_weeks_held": len(held[h]) for h in held},
            **{f"{h}_mean_excess_when_held": float(np.nanmean(E[held[h], j])) if held[h] else None for h in held},
            "H3_weeks_in_cash": int(dn.sum()),
            "H3_mean_y_trend_up": float(Y[up, j].mean()) if up.any() else None,
            "H3_mean_y_trend_down": float(Y[dn, j].mean()) if dn.any() else None,
        }
        f = F7[:, j][np.isfinite(F7[:, j])] * 1e4
        d["funding_f7_bp_quantiles"][a] = ({q: float(np.percentile(f, q)) for q in (5, 50, 95)} if len(f) else None)
    fb = FB[np.isfinite(FB)] * 1e4
    d["funding_fb_bp_quantiles"] = {q: float(np.percentile(fb, q)) for q in (5, 50, 95)} if len(fb) else None
    return d


# ---------------------------------------------------------------- GUARDIAN backtest (reported only)
def guardian_backtests(panel: Panel, dec, picks, T56, crowded, F7, T28, cfg: Config) -> dict:
    """Each hypothesis as candidates at the decision bars, through PortfolioSim and Guardian.check with
    risk settings unchanged. Hold one week (2,016 bars), no stop or target. Candidates are offered in
    score order, so GUARDIAN's max_positions decides which are taken when more qualify."""
    bcfg =_with_strategy(cfg, hold_bars=WEEK, stop_loss_bps=1e9, take_profit_bps=1e9)
    A, W = len(panel.assets), len(dec) - 1
    qv30 = np.array([np.nansum(panel.quote_volume[max(0, int(t) - 30 * DAY + 1):int(t) + 1], axis=0) for t in dec[:-1]])
    rows = {h: [] for h in HYP}
    for w in range(W):
        t = int(dec[w])
        for a in picks["H1"][w]:
            rows["H1"].append((t, a, -float(F7[w, a])))
        for a in picks["H4"][w]:
            rows["H4"].append((t, a, float(T28[w, a])))
        if not crowded[w]:
            for a in range(A):
                rows["H2"].append((t, a, float(qv30[w, a])))
        for a in np.nonzero(np.isfinite(T56[w]) & (T56[w] > 0))[0]:
            rows["H3"].append((t, int(a), float(T56[w, a])))
    out = {"settings": {"hold_bars": WEEK, "stops": "none", "position_fraction": bcfg.execution.position_fraction,
                        "max_positions": bcfg.execution.max_positions, "max_drawdown_frac": bcfg.risk.max_drawdown_frac,
                        "round_trip_cost_bps": bcfg.execution.round_trip_cost_bps}}
    start, end = int(dec[0]), int(dec[-1]) + 1
    for h in HYP:
        c = pd.DataFrame(rows[h], columns=["t", "asset", "score"])
        c = c.assign(direction=1, exp_ret=0.0, cls="STUDY015")
        bt = run_backtest(panel, c, bcfg, start, end, label=f"study015_{h}")
        eq = bt.equity
        dd = float(np.max(1 - eq / np.maximum.accumulate(eq))) if len(eq) else 0.0
        dec_df = bt.decisions
        rej = dec_df[dec_df["status"] == "REJECTED"] if len(dec_df) else dec_df
        reasons = Counter(r for rs in (rej["reasons"] if len(rej) else []) for r in str(rs).split(";") if r)
        out[h] = {"net_pnl_usd": float(eq[-1] - bcfg.execution.starting_capital), "max_drawdown": dd,
                  "trades": int(len(bt.trades)), "candidates": int(len(c)),
                  "accepted": int((dec_df["status"] == "ACCEPTED").sum()) if len(dec_df) else 0,
                  "rejections": dict(reasons), "drawdown_halt": bool(reasons.get("drawdown_halt", 0)),
                  "fees_usd": float(bt.trades["fees"].sum()) if len(bt.trades) else 0.0}
    return out


def _with_strategy(cfg: Config, **kw) -> Config:
    from dataclasses import replace
    return replace(cfg, strategy=replace(cfg.strategy, **kw))


# ---------------------------------------------------------------- run once
def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 015 has already been run; it is run once only")
    cfg = load_config(overrides={"data": SPOT})
    if cfg.execution.cost_model != "assumed" or abs(cfg.execution.round_trip_cost_bps - 26.0) > 1e-9:
        raise SystemExit("protocol fixes 26 bp round trips (assumed costs)")
    panel = load_panel(cfg)
    funding = load_funding(FUNDING, cfg.data.assets)
    _log(f"panel {panel.fingerprint()}: {len(panel.ts)} bars {pd.Timestamp(int(panel.ts[0]), unit='ms')} .. "
         f"{pd.Timestamp(int(panel.ts[-1]), unit='ms')}; funding {funding_fingerprint(FUNDING)}")
    side = cfg.execution.fee_bps + cfg.execution.assumed_side_cost_bps
    r = evaluate(panel, funding, side_bps=side, cfg=cfg)
    s = r["summary"] | {"fingerprints": {"spot": panel.fingerprint(), "funding": funding_fingerprint(FUNDING)},
                        "seed": SEED, "n_random": N_RANDOM, "side_cost_bps": side,
                        "history_2y_test_split": "not touched",
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    OUT.mkdir(parents=True, exist_ok=True)
    r["weekly"].to_csv(OUT / "weekly.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=_json))
    _log(json.dumps({h: {k: s["hypotheses"][h][k] for k in ("estimate", "t", "p_one_sided", "S", "E1", "E2", "E3", "E4",
                                                             "verdict")} for h in HYP}, default=_json, indent=1))


def _json(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
