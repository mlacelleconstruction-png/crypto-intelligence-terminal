"""Study 017 runner — implements reports/study_017_protocol.md (study 015's H1 on a second period).

    python -m cit.study017 run     # once only; refuses a second run

94 weekly decisions in two segments (2024-09-23 .. 2026-04-20 and 2026-09-21 .. 2026-11-30). The weeks in between
fall in history_2y's test split, used by study 012; the price panels are cut so that no outcome there can be read.
H1 (2 lowest F7) is the primary test, alone at 5 %. H2 (2 lowest F7 minus the coin's own 52-Monday median) and H3
(4 lowest with a keep-while-rank-<=5 buffer) get a verdict only if H1 is REPLICATED.
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .config import ROOT, Config, load_config
from .data.store import Panel, load_panel
from .funding import funding_fingerprint, load_funding
from .study011 import holm
from .study015 import (NW_LAGS, PAIR, WEEK, WEEK_MS, _fit, _json, _p, _with_strategy, basket_returns, f7_at, nw_ols,
                       pick, simulate, weekly_outcomes)
from .study016 import bnb_checks, decision_bars

OUT = ROOT / "reports" / "study_017"
STUDY015_WEEKLY = ROOT / "reports" / "study_015" / "weekly.csv"
FUNDING, FUNDING_015 = "history_2y", "history_2020"
OVERLAP_MS = (1_693_526_400_000, 1_726_790_400_000)      # 2023-09-01 .. 2024-09-20 (end exclusive)


@dataclass(frozen=True)
class Segment:
    name: str
    dataset: str
    first_ms: int        # first decision Monday 00:00 UTC
    weeks: int
    lo: str              # first bar of the panel
    hi: str              # end of the panel, exclusive


# A ends before the first bar of history_2y's test split (2026-04-27 01:00). B's first hour is read only by
# GUARDIAN's data-validity and liquidity check; its last fill may search up to 2026-12-08 00:05 (study 015's rule).
SEGMENTS = (Segment("A", "history_2y", 1_727_049_600_000, 83, "2024-09-20 00:00", "2026-04-27 01:00"),
            Segment("B", "forward_2026q4", 1_789_948_800_000, 11, "2026-09-20 23:00", "2026-12-08 00:10"))
HYP = ("H1", "H2", "H3")
MED_PREV = 52                                  # H2: previous Mondays in the coin's own median
QUAD, KEEP_RANK = 4, 5                         # H3: coins held; a held coin stays while its rank is <= 5
GROSS_REF = 0.009092577182152872               # study 015 H1 estimate (reports/study_015/summary.json)
Z_CRIT, ALPHA = 1.645, 0.05
BLOCK_EDGES = (31, 62)                         # E3: weeks 1-31, 32-62, 63-94 of the joined series
MIN_WEEKS, DEGEN_CHANGE = 80, 0.10
SEED, N_RANDOM = 17, 1000


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def _ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def cut_panel(panel: Panel, seg: Segment) -> Panel:
    """Only the bars of one segment: nothing outside [lo, hi) can be read afterwards."""
    a, b = np.searchsorted(panel.ts, [_ms(seg.lo), _ms(seg.hi)])
    return panel.slice(int(a), int(b))


# ---------------------------------------------------------------- signals
def r7_at(funding: dict, assets: list[str], mondays: np.ndarray) -> np.ndarray:
    """R7 (W, A) = F7 minus the median of the coin's F7 on the previous 52 Mondays (current week excluded).
    NaN unless F7 exists now and on all 52 earlier Mondays. Uses funding before each Monday only."""
    out = np.full((len(mondays), len(assets)), np.nan)
    for i, m in enumerate(mondays):
        f = f7_at(funding, assets, int(m) + WEEK_MS * np.arange(-MED_PREV, 1, dtype="int64"))
        ok = np.isfinite(f).all(axis=0)
        out[i, ok] = f[-1, ok] - np.median(f[:-1, ok], axis=0)
    return out


def pick_buffered(score: np.ndarray, held: list[int]) -> list[int]:
    """H3: keep held coins ranked 5 or better, then fill to 4 with the lowest-ranked coins not held."""
    ranked = pick(score, len(score), lowest=True)
    keep = [a for a in ranked[:KEEP_RANK] if a in held]
    return (keep + [a for a in ranked if a not in keep])[:QUAD]


def weights(picks: list[list[int]], A: int, size: int) -> np.ndarray:
    Wt = np.zeros((len(picks), A))
    for w, p in enumerate(picks):
        Wt[w, p] = 1.0 / size
    return Wt


# ---------------------------------------------------------------- statistics
def nw_mean(x: np.ndarray) -> tuple[float, float]:
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return float("nan"), float("nan")
    b, se = _fit(nw_ols, x, np.ones((len(x), 1)), NW_LAGS)
    return float(b[0]), float(se[0])


def timing_component(Wt: np.ndarray, E: np.ndarray) -> tuple[float, float]:
    """(T, fixed-holdings part). T = mean weekly excess of the held coins - sum_a f_a x mean excess of coin a, with f_a
    coin a's share of all holdings. Rows of Wt need at least one held coin with a known excess."""
    share, fin = Wt / Wt.sum(axis=1, keepdims=True), np.isfinite(E)
    weekly = (share * np.where(fin, E, 0.0)).sum(axis=1) / (share * fin).sum(axis=1)
    fixed = float((share.mean(axis=0) * np.nanmean(E, axis=0)).sum())
    return float(weekly.mean()) - fixed, fixed


def timing_percentile(Wt: np.ndarray, E: np.ndarray, T: float, n: int, seed: int) -> float:
    """Share (%) of n random re-orderings of the weekly picks whose timing component is below T."""
    rng = np.random.default_rng(seed)
    r = np.array([timing_component(Wt[rng.permutation(len(Wt))], E)[0] for _ in range(n)])
    return float((r < T).mean() * 100)


def seg_changes(picks: list[list[int]], seg_of: np.ndarray) -> tuple[int, int]:
    """(weeks whose held set differs from the week before, steps), within segments only."""
    steps = [w for w in range(1, len(picks)) if seg_of[w] == seg_of[w - 1]]
    return sum(set(picks[w]) != set(picks[w - 1]) for w in steps), len(steps)


def simulate_segments(Wt: np.ndarray, Y: np.ndarray, seg_of: np.ndarray, side: float) -> dict:
    """study 015's weekly strategy, run separately in each segment (each starts in cash and pays its own exit)."""
    parts = [simulate(Wt[seg_of == s], Y[seg_of == s], side) for s in np.unique(seg_of)]
    return {"r_net": np.concatenate([p["r_net"] for p in parts]), "r_gross": np.concatenate([p["r_gross"] for p in parts]),
            "turnover": np.concatenate([p["turnover"] for p in parts]),
            "held_missing": sum(p["held_missing"] for p in parts)}


def random_picks(picks: list[list[int]], elig: list[np.ndarray], seg_of: np.ndarray, rng) -> list[list[int]]:
    """Random eligible coins: as many held, and as many swapped in the same weeks, as in `picks`."""
    rp: list[list[int]] = []
    for w, p in enumerate(picks):
        el, k = [int(a) for a in elig[w]], len(p)
        if w == 0 or seg_of[w] != seg_of[w - 1]:
            cur, n_keep = [], 0
            pool = el
        else:
            stay = [a for a in rp[-1] if a in el]
            n_keep = min(k - len(set(p) - set(picks[w - 1])), len(stay))
            cur = [int(a) for a in rng.choice(stay, size=n_keep, replace=False)] if n_keep > 0 else []
            pool = [a for a in el if a not in rp[-1]]
            if len(pool) < k - len(cur):                      # too few other coins: allow a just-sold one
                pool = [a for a in el if a not in cur]
        need = k - len(cur)
        rp.append(cur + ([int(a) for a in rng.choice(pool, size=need, replace=False)] if need else []))
    return rp


def random_e2(picks, elig, seg_of, size: int, Y: np.ndarray, rb: np.ndarray, ok: np.ndarray, side: float, n: int,
              seed: int) -> np.ndarray:
    """E2 of n random strategies with the strategy's own turnover pattern (reported only)."""
    rng = np.random.default_rng(seed)
    out = np.empty(n)
    for i in range(n):
        Wt = weights(random_picks(picks, elig, seg_of, rng), Y.shape[1], size)
        out[i] = np.mean((np.log1p(simulate_segments(Wt, Y, seg_of, side)["r_net"]) - np.log1p(rb))[ok])
    return out


# ---------------------------------------------------------------- evaluation
def h1_verdict(r: dict) -> tuple[str, str | None]:
    """The protocol's table, read from top to bottom."""
    if r["degenerate"]:
        return "DEGENERATE", None
    below = bool(np.isfinite(r["z_vs_study015"]) and r["z_vs_study015"] < -Z_CRIT)
    if r["S"] and r["E2"] and r["E3"] and r["E5"]:
        return "REPLICATED", "smaller than in study 015" if below else None
    if r["estimate"] <= 0 or below:
        return "NOT REPLICATED", None
    return "INCONCLUSIVE", None


def evaluate(panels: list[Panel], funding: dict, segments=SEGMENTS, side_bps: float = 13.0, n_random: int = N_RANDOM,
             seed: int = SEED, cfg: Config | None = None, guardian: bool = True, block_edges=BLOCK_EDGES,
             min_weeks: int = MIN_WEEKS, pooled_prior: np.ndarray | None = None) -> dict:
    assets, A, side = list(panels[0].assets), len(panels[0].assets), side_bps / 1e4
    if any(list(p.assets) != assets for p in panels):
        raise ValueError("segments have different assets")
    decs, Ys, mons, truncated = [], [], [], {}
    for p, sg in zip(panels, segments):
        dec, tr = decision_bars(p.ts, sg.first_ms, sg.weeks)
        decs.append(dec)
        Ys.append(weekly_outcomes(p, dec))
        mons.append(sg.first_ms + WEEK_MS * np.arange(sg.weeks, dtype="int64"))
        truncated[sg.name] = tr
    Y, mondays = np.vstack(Ys), np.concatenate(mons)
    seg_of = np.concatenate([np.full(sg.weeks, i) for i, sg in enumerate(segments)])
    W = len(Y)
    with np.errstate(invalid="ignore"):
        E = Y - np.nanmean(Y, axis=1, keepdims=True)
    rb = basket_returns(Y)
    F7, R7 = f7_at(funding, assets, mondays), r7_at(funding, assets, mondays)

    h3: list[list[int]] = []
    for w in range(W):
        h3.append(pick_buffered(F7[w], h3[-1] if w and seg_of[w] == seg_of[w - 1] else []))
    picks = {"H1": [pick(F7[w], PAIR, lowest=True) for w in range(W)],
             "H2": [pick(R7[w], PAIR, lowest=True) for w in range(W)], "H3": h3}
    score = {"H1": F7, "H2": R7, "H3": F7}
    size = {"H1": PAIR, "H2": PAIR, "H3": QUAD}
    blocks = np.searchsorted(np.asarray(block_edges), np.arange(W), side="right")

    res: dict = {}
    for h in HYP:
        x = np.array([np.nanmean(E[w, p]) if len(p) and np.isfinite(E[w, p]).any() else np.nan
                      for w, p in enumerate(picks[h])])
        Wt = weights(picks[h], A, size[h])
        sim = simulate_segments(Wt, Y, seg_of, side)
        with np.errstate(invalid="ignore"):
            d = np.log1p(sim["r_net"]) - np.log1p(rb)
        ok = np.array([len(p) > 0 for p in picks[h]]) & np.isfinite(x) & np.isfinite(d)
        est, se = nw_mean(x[ok])
        t = est / se if np.isfinite(se) and se > 0 else float("nan")
        z = (est - GROSS_REF) / se if np.isfinite(se) and se > 0 else float("nan")
        changed, steps = seg_changes(picks[h], seg_of)
        n_eval = int(ok.sum())
        T, fixed = timing_component(Wt[ok], E[ok]) if n_eval else (float("nan"), float("nan"))
        by_block = [float(d[ok & (blocks == b)].mean()) if (ok & (blocks == b)).any() else float("nan")
                    for b in range(len(block_edges) + 1)]
        e2 = float(d[ok].mean()) if n_eval else float("nan")
        elig = [np.nonzero(np.isfinite(score[h][w]))[0] for w in range(W)]
        rand = random_e2(picks[h], elig, seg_of, size[h], Y, rb, ok, side, n_random, seed)
        cum = float(np.log1p(sim["r_net"]).sum())
        srt = np.sort(x[ok])
        res[h] = {
            "stat": "mean weekly gross excess of the held coins", "estimate": est, "se": se, "t": t,
            "p_one_sided": _p(t, True), "z_vs_study015": z, "n_weeks": n_eval, "change_weeks": changed,
            "change_steps": steps, "change_share": changed / steps,
            "degenerate": bool(changed / steps < DEGEN_CHANGE or n_eval < min_weeks),
            "E2_value": e2, "E2": e2 > 0, "E3_by_block": by_block, "E3": sum(v > 0 for v in by_block) >= 2,
            "E5_timing": T, "E5_fixed_holdings": fixed, "E5": T > 0,
            "E5_percentile_of_reorderings": timing_percentile(Wt[ok], E[ok], T, n_random, seed),
            "mean_turnover_per_week": float(sim["turnover"].mean()),
            "reported_only": {
                "E1_net_cum_log_return": cum, "E1": cum > 0,
                "gross_cum_log_return": float(np.log1p(sim["r_gross"]).sum()),
                "E4_percentile": float((rand < e2).mean() * 100), "E4_random_p95": float(np.percentile(rand, 95)),
                "E4_random_mean": float(rand.mean()), "E4": bool(e2 > np.percentile(rand, 95))},
            "estimate_without_5_best_weeks": float(srt[:-5].mean()), "estimate_without_10_best_weeks": float(srt[:-10].mean()),
            "held_missing_outcomes": sim["held_missing"], "weekly_sd": float(x[ok].std(ddof=1)),
            "x": x, "d": d, "r_net": sim["r_net"], "ok": ok}

    # H1 alone at 5 %; H2 and H3 (Holm across the two) only if H1 is REPLICATED
    r1 = res["H1"]
    r1["S"] = bool(r1["estimate"] > 0 and r1["p_one_sided"] < ALPHA)
    r1["verdict"], r1["label"] = h1_verdict(r1)
    sig = holm({h: res[h]["p_one_sided"] for h in ("H2", "H3") if not res[h]["degenerate"]}, ALPHA)
    res["H3"]["turnover_below_H1"] = bool(res["H3"]["mean_turnover_per_week"] < r1["mean_turnover_per_week"])
    for h in ("H2", "H3"):
        r = res[h]
        r["S"] = bool(r["estimate"] > 0 and sig.get(h, False))
        good = r["S"] and r["E2"] and r["E3"] and r["E5"] and r.get("turnover_below_H1", True)
        if r1["verdict"] != "REPLICATED":
            r["verdict"] = "DESCRIPTIVE (H1 not REPLICATED)"
        else:
            r["verdict"] = "DEGENERATE" if r["degenerate"] else ("SUPPORTED" if good else "FAIL")

    out = {"hypotheses": {h: {k: v for k, v in res[h].items() if k not in ("x", "d", "r_net", "ok")} for h in HYP},
           "basket": {"cum_log_return": float(np.log1p(rb).sum()),
                      "cum_log_return_by_segment": {sg.name: float(np.log1p(rb[seg_of == i]).sum())
                                                    for i, sg in enumerate(segments)}},
           "weeks": W, "segments": [{"name": sg.name, "weeks": sg.weeks, "first_decision": str(_ts(m[0])),
                                     "last_decision": str(_ts(m[-1])), "last_week_ends": str(_ts(m[-1] + WEEK_MS)),
                                     "panel_first_bar": str(_ts(p.ts[0])), "panel_last_bar": str(_ts(p.ts[-1]))}
                                    for sg, m, p in zip(segments, mons, panels)],
           "missing": {"outcomes": int((~np.isfinite(Y)).sum()), "f7": int((~np.isfinite(F7)).sum()),
                       "r7": int((~np.isfinite(R7)).sum()), "last_fill_window_bars_beyond_data": truncated},
           "descriptive": descriptive(res, picks, E, F7, rb, seg_of, segments, mondays, assets, pooled_prior)}
    if guardian:
        cfg = cfg or load_config()
        out["guardian_backtest"] = {sg.name: guardian_backtest(p, dec, [picks, score], seg_of == i, cfg)
                                    for i, (sg, p, dec) in enumerate(zip(segments, panels, decs))}
    weekly = pd.DataFrame({"decision": pd.to_datetime(mondays, unit="ms"), "segment": [segments[i].name for i in seg_of],
                           "basket_return": rb,
                           **{f"{h}_coins": ["+".join(assets[a] for a in p) for p in picks[h]] for h in HYP},
                           **{f"{h}_{k}": res[h][k] for h in HYP for k in ("x", "r_net", "d")},
                           **{f"F7_{a}": F7[:, j] for j, a in enumerate(assets)},
                           **{f"R7_{a}": R7[:, j] for j, a in enumerate(assets)}})
    return {"summary": out, "weekly": weekly}


def _ts(ms) -> pd.Timestamp:
    return pd.Timestamp(int(ms), unit="ms")


def descriptive(res, picks, E, F7, rb, seg_of, segments, mondays, assets, pooled_prior) -> dict:
    years = pd.to_datetime(mondays, unit="ms").year.to_numpy()
    d: dict = {"by_segment": {}, "by_year": {}, "by_coin": {}, "paired_differences": {}}

    def group(m):
        return {"weeks": int(m.sum()), "basket_cum_log_return": float(np.log1p(rb[m]).sum()),
                **{f"{h}_{n}": float(np.nanmean(res[h][k][m])) for h in HYP
                   for k, n in (("x", "gross_excess"), ("d", "net_log_excess"))}}
    for i, sg in enumerate(segments):
        d["by_segment"][sg.name] = group(seg_of == i)
    for y in np.unique(years):
        d["by_year"][int(y)] = group(years == y)
    for j, a in enumerate(assets):
        c = {"mean_weekly_excess_all_weeks": float(np.nanmean(E[:, j])),
             "f7_bp_median": float(np.nanmedian(F7[:, j]) * 1e4)}
        for h in HYP:
            held = [w for w, p in enumerate(picks[h]) if j in p]
            c[f"{h}_weeks_held"] = len(held)
            c[f"{h}_mean_excess_when_held"] = float(np.nanmean(E[held, j])) if held else None
        d["by_coin"][a] = c
    for h in ("H2", "H3"):
        m, se = nw_mean(res[h]["x"] - res["H1"]["x"])
        d["paired_differences"][f"{h}-H1"] = {"mean": m, "se": se, "t": m / se if se > 0 else None}
    if "BNB" in assets:
        d["bnb"] = bnb_checks(assets, picks["H1"], E, F7)
    if pooled_prior is not None:
        m, se = nw_mean(np.concatenate([pooled_prior, res["H1"]["x"]]))
        d["pooled_2021_2026"] = {"label": "BIASED: includes the 2021-2024 data that produced H1", "estimate": m, "se": se,
                                 "t": m / se, "weeks": int(np.isfinite(pooled_prior).sum() + np.isfinite(res["H1"]["x"]).sum())}
    return d


def guardian_backtest(panel: Panel, dec: np.ndarray, picks_score, mask: np.ndarray, cfg: Config) -> dict:
    """As study 015: each hypothesis as candidates at the decision bars, through PortfolioSim and Guardian.check with
    risk settings unchanged. Hold one week, no stop or target. A fresh $10,000 portfolio per segment."""
    bcfg = _with_strategy(cfg, hold_bars=WEEK, stop_loss_bps=1e9, take_profit_bps=1e9)
    picks, score = picks_score
    weeks = np.nonzero(mask)[0]
    out = {"settings": {"position_fraction": bcfg.execution.position_fraction, "max_positions": bcfg.execution.max_positions,
                        "max_drawdown_frac": bcfg.risk.max_drawdown_frac,
                        "round_trip_cost_bps": bcfg.execution.round_trip_cost_bps}}
    for h in HYP:
        rows = [(int(dec[i]), a, -float(score[h][w, a])) for i, w in enumerate(weeks) for a in picks[h][w]]
        c = pd.DataFrame(rows, columns=["t", "asset", "score"]).assign(direction=1, exp_ret=0.0, cls="STUDY017")
        bt = run_backtest(panel, c, bcfg, int(dec[0]), int(dec[-1]) + 1, label=f"study017_{h}")
        eq, dd = bt.equity, bt.decisions
        rej = dd[dd["status"] == "REJECTED"] if len(dd) else dd
        reasons = Counter(r for rs in (rej["reasons"] if len(rej) else []) for r in str(rs).split(";") if r)
        halt = [int(r["ts"]) for _, r in rej.iterrows() if "drawdown_halt" in str(r["reasons"])] if len(rej) else []
        out[h] = {"net_pnl_usd": float(eq[-1] - bcfg.execution.starting_capital),
                  "max_drawdown": float(np.max(1 - eq / np.maximum.accumulate(eq))), "trades": int(len(bt.trades)),
                  "candidates": int(len(c)), "accepted": int((dd["status"] == "ACCEPTED").sum()) if len(dd) else 0,
                  "rejections": dict(reasons), "first_halt_decision": str(_ts(min(halt))) if halt else None,
                  "fees_usd": float(bt.trades["fees"].sum()) if len(bt.trades) else 0.0}
    return out


# ---------------------------------------------------------------- run once
def check_overlap(new: dict, old: dict, lo_ms: int = OVERLAP_MS[0], hi_ms: int = OVERLAP_MS[1]) -> dict:
    """The new funding download must equal study 015's over the weeks both cover. Stops on any difference."""
    out = {}
    for a in old:
        (t1, r1), (t0, r0) = new.get(a, (np.array([]), np.array([]))), old[a]
        m1, m0 = (t1 >= lo_ms) & (t1 < hi_ms), (t0 >= lo_ms) & (t0 < hi_ms)
        if not m0.any() or not np.array_equal(t1[m1], t0[m0]) or not np.array_equal(r1[m1], r0[m0]):
            raise SystemExit(f"funding overlap differs from study 015's dataset for {a}; stopped before any outcome")
        out[a] = int(m0.sum())
    return out


def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 017 has already been run; it is run once only")
    cfg = load_config()
    if cfg.execution.cost_model != "assumed" or abs(cfg.execution.round_trip_cost_bps - 26.0) > 1e-9:
        raise SystemExit("protocol fixes 26 bp round trips (assumed costs)")
    funding = load_funding(FUNDING, cfg.data.assets)
    overlap = check_overlap(funding, load_funding(FUNDING_015, cfg.data.assets))
    _log(f"funding {funding_fingerprint(FUNDING)}; overlap with study 015 identical: {overlap}")
    panels, fps = [], {}
    for sg in SEGMENTS:
        c = load_config(overrides={"data": {"dataset": sg.dataset, "start_date": sg.lo, "end_date": sg.hi}})
        p = cut_panel(load_panel(c), sg)
        assert p.kind == "HISTORICAL" and p.ts[0] >= _ms(sg.lo) and p.ts[-1] < _ms(sg.hi)
        panels.append(p)
        fps[f"spot_{sg.name}"] = p.fingerprint()
        _log(f"segment {sg.name}: {len(p.ts)} bars {_ts(p.ts[0])} .. {_ts(p.ts[-1])} {fps[f'spot_{sg.name}']}")
    side = cfg.execution.fee_bps + cfg.execution.assumed_side_cost_bps
    prior = pd.read_csv(STUDY015_WEEKLY)["H1_x"].to_numpy(float)
    r = evaluate(panels, funding, side_bps=side, cfg=cfg, pooled_prior=prior)
    s = r["summary"] | {"fingerprints": fps | {"funding": funding_fingerprint(FUNDING)}, "funding_overlap_prints": overlap,
                        "seed": SEED, "n_random": N_RANDOM, "side_cost_bps": side, "protocol": "reports/study_017_protocol.md",
                        "history_2y_test_split": "not read (panel A ends 2026-04-27 00:55)",
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=_json))
    r["weekly"].to_csv(OUT / "weekly.csv", index=False)
    _log(json.dumps({h: {k: s["hypotheses"][h][k] for k in ("estimate", "se", "t", "p_one_sided", "z_vs_study015", "S",
                                                             "E2_value", "E2", "E3_by_block", "E3", "E5_timing", "E5",
                                                             "verdict")} for h in HYP}, default=_json, indent=1))


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
