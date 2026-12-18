"""Study 018 runner — implements reports/study_018_protocol.md (Wikipedia attention and next-week returns).

    python -m cit.study018 run     # once only; refuses a second run

210 weekly decisions in three segments (2022-06-27 .. 2024-09-09, 2024-09-23 .. 2026-04-20, 2026-09-21 .. 2026-11-30).
H1: hold BTC in weeks when views of "Bitcoin" are above their level of the 4 weeks before, otherwise cash.
H2: hold the 2 of 5 coins whose own article's views rose most. Holm at 5 % across the two. Views stop on the Friday
before the Monday decision. Price panels are cut so that no outcome in the left-out weeks can be read.
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .config import ROOT, Config, load_config
from .data.store import Panel, load_panel
from .pageviews import ARTICLES, load_views, views_fingerprint
from .study011 import holm
from .study015 import (DAY_MS, NW_LAGS, PAIR, SIG_BACK, WEEK, WEEK_MS, _fit, _json, _p, _with_strategy, basket_returns,
                       last_valid, nw_ols, pick, sharpe, weekly_outcomes)
from .study016 import decision_bars
from .study017 import (Segment, _log, _ms, _ts, cut_panel, nw_mean, random_e2, seg_changes, simulate_segments,
                       timing_component, weights)

OUT = ROOT / "reports" / "study_018"
VIEWS = "attention_2020"
ASSETS = list(ARTICLES)                        # BTC, ETH, SOL, DOGE, ADA
BTC = 0
SEGMENTS = (Segment("A", "history_2020", 1_656_288_000_000, 116, "2022-06-19 23:00", "2024-09-17 00:10"),
            Segment("B", "history_2y", 1_727_049_600_000, 83, "2024-09-20 00:00", "2026-04-27 01:00"),
            Segment("C", "forward_2026q4", 1_789_948_800_000, 11, "2026-09-20 23:00", "2026-12-08 00:10"))
THESIS = Segment("thesis period", "history_2020", 1_600_646_400_000, 92, "2020-09-20 00:00", "2022-06-28 00:10")
HYP = ("H1", "H2")
CUTOFF_DAYS, V_DAYS, BASE_WEEKS = 3, 7, 4      # last view day = Monday - 3 (Friday); 7-day total; 4 earlier weeks
PUBLISHED = 0.0184                             # Liu & Tsyvinski: next-week log return per standard deviation
Z_CRIT, ALPHA = 1.645, 0.05
BLOCK_EDGES = (70, 140)                        # E3: weeks 1-70, 71-140, 141-210 of the joined series
MIN_WEEKS, SHARE_LO, SHARE_HI, DEGEN_CHANGE = 170, 0.15, 0.85, 0.10
BOT_DAYS = (("2025-03-20", "2025-03-20"), ("2025-11-01", "2025-12-01"))     # both ends inclusive
SEED, N_RANDOM = 18, 1000


# ---------------------------------------------------------------- signal
def att_at(views: dict, assets: list[str], mondays: np.ndarray) -> np.ndarray:
    """ATT (W, A) = ln(views of the 7 days ending on Friday) - ln(mean weekly views of the 4 weeks before).
    NaN if any of the 35 days is missing. Reads no day after the Friday before each Monday."""
    n = V_DAYS * (BASE_WEEKS + 1)
    out = np.full((len(mondays), len(assets)), np.nan)
    for j, a in enumerate(assets):
        day, v = views[a]
        for i, m in enumerate(mondays):
            last = int(m) - CUTOFF_DAYS * DAY_MS
            lo, hi = np.searchsorted(day, [last - (n - 1) * DAY_MS, last + 1])
            w = v[lo:hi]
            if len(w) == n and w[-V_DAYS:].sum() > 0 and w[:-V_DAYS].sum() > 0:
                out[i, j] = np.log(w[-V_DAYS:].sum()) - np.log(w[:-V_DAYS].sum() / BASE_WEEKS)
    return out


def bot_weeks(mondays: np.ndarray) -> np.ndarray:
    """Weeks whose 35 input days touch a date where Wikimedia's bot correction starts or is missing."""
    last = np.asarray(mondays) - CUTOFF_DAYS * DAY_MS
    first = last - (V_DAYS * (BASE_WEEKS + 1) - 1) * DAY_MS
    return np.any([(first <= _ms(b)) & (last >= _ms(a)) for a, b in BOT_DAYS], axis=0)


def prev_week_return(panel: Panel, dec: np.ndarray, a: int) -> np.ndarray:
    """ln(close at the decision bar / close 7 days earlier); NaN without 7 earlier days in the panel."""
    out = np.full(len(dec) - 1, np.nan)
    for i, t in enumerate(dec[:-1]):
        if t >= WEEK:
            now, past = (last_valid(panel.close, int(u), SIG_BACK)[a] for u in (t, t - WEEK))
            out[i] = np.log(now / past)
    return out


# ---------------------------------------------------------------- statistics
def slope(y: np.ndarray, att: np.ndarray, ok: np.ndarray, extra: np.ndarray | None = None) -> dict:
    """y on ATT / sd(ATT) (and optionally one more regressor), Newey-West, over the weeks in ok."""
    sd = float(att[ok].std(ddof=1)) if ok.sum() > 1 else float("nan")
    if not sd > 0:
        return {"estimate": float("nan"), "se": float("nan"), "t": float("nan"), "n_weeks": int(ok.sum()), "att_sd": sd}
    X = [np.ones(ok.sum()), att[ok] / sd] + ([extra[ok]] if extra is not None else [])
    b, se = _fit(nw_ols, y[ok], np.column_stack(X), NW_LAGS)
    out = {"estimate": float(b[1]), "se": float(se[1]), "t": float(b[1] / se[1]) if se[1] > 0 else float("nan"),
           "n_weeks": int(ok.sum()), "att_sd": sd}
    if extra is not None:
        out |= {"prev_return_coef": float(b[2]), "prev_return_t": float(b[2] / se[2]),
                "corr_att_prev_return": float(np.corrcoef(att[ok], extra[ok])[0, 1])}
    return out


def gain(r_net: np.ndarray, pos: np.ndarray, r: np.ndarray, m: np.ndarray) -> float:
    """G = mean net return - (share of weeks in the coin) x (the coin's mean return), over the weeks in m."""
    return float(r_net[m].mean() - pos[m].mean() * r[m].mean()) if m.any() else float("nan")


def timing(y: np.ndarray, att: np.ndarray, seg_of: np.ndarray, side: float) -> dict:
    """The hold/cash rule on one coin: in the coin when ATT > 0, otherwise (or with no ATT) in cash."""
    pos = np.nan_to_num(att, nan=0.0) > 0
    sim = simulate_segments(pos[:, None].astype(float), y[:, None], seg_of, side)
    return {"pos": pos, "r": np.exp(y) - 1, "ok": np.isfinite(y) & np.isfinite(att), **sim}


def shifted_gains(pos: np.ndarray, y: np.ndarray, r: np.ndarray, ok: np.ndarray, seg_of: np.ndarray, side: float,
                  n: int, seed: int) -> np.ndarray:
    """G of n random circular shifts of the hold/cash series (reported only)."""
    shifts = np.random.default_rng(seed).integers(1, len(pos), n)
    g = {}
    for k in np.unique(shifts):
        p = np.roll(pos, k)
        g[k] = gain(simulate_segments(p[:, None].astype(float), y[:, None], seg_of, side)["r_net"], p, r, ok)
    return np.array([g[k] for k in shifts])


def h1_verdict(r: dict) -> tuple[str, str | None]:
    if r["degenerate"]:
        return "DEGENERATE", None
    if r["S"] and r["E2"] and r["E3"]:
        return "SUPPORTED", None
    return "FAIL", "published effect ruled out" if r["z_vs_published"] < -Z_CRIT else "not settled"


def h2_verdict(r: dict) -> str:
    if r["degenerate"]:
        return "DEGENERATE"
    return "SUPPORTED" if r["S"] and r["E2"] and r["E3"] and r["E5"] else "FAIL"


def outcomes(panels: list[Panel], segments) -> tuple:
    """(decision bars per segment, Y, Mondays, segment index per week, bars beyond the data per segment)."""
    decs, Ys, mons, truncated = [], [], [], {}
    for p, sg in zip(panels, segments):
        dec, truncated[sg.name] = decision_bars(p.ts, sg.first_ms, sg.weeks)
        decs.append(dec)
        Ys.append(weekly_outcomes(p, dec))
        mons.append(sg.first_ms + WEEK_MS * np.arange(sg.weeks, dtype="int64"))
    seg_of = np.repeat(np.arange(len(segments)), [s.weeks for s in segments])
    return decs, np.vstack(Ys), np.concatenate(mons), seg_of, truncated


def score(Y: np.ndarray, ATT: np.ndarray, seg_of: np.ndarray, side: float, block_edges=BLOCK_EDGES,
          min_weeks: int = MIN_WEEKS) -> dict:
    """Both hypotheses with every criterion and verdict of the protocol. Arrays only; no data access."""
    W = len(Y)
    blocks = np.searchsorted(np.asarray(block_edges), np.arange(W), side="right")
    in_blocks = [blocks == b for b in range(len(block_edges) + 1)]

    tm = timing(Y[:, BTC], ATT[:, BTC], seg_of, side)
    ok, pos = tm["ok"], tm["pos"]
    h1 = {"stat": "BTC next-week log return per standard deviation of ATT", **slope(Y[:, BTC], ATT[:, BTC], ok)}
    h1["z_vs_published"] = (h1["estimate"] - PUBLISHED) / h1["se"] if h1["se"] > 0 else float("nan")
    by = [gain(tm["r_net"], pos, tm["r"], ok & m) for m in in_blocks]
    f, G = (float(pos[ok].mean()) if ok.any() else float("nan")), gain(tm["r_net"], pos, tm["r"], ok)
    h1 |= {"share_in_btc": f, "degenerate": bool(ok.sum() < min_weeks or not SHARE_LO <= f <= SHARE_HI),
           "G": G, "E2": G > 0, "E3_by_block": by, "E3": sum(v > 0 for v in by) >= 2, "E5": "built into G",
           "mean_turnover_per_week": float(tm["turnover"].mean()), "held_missing_outcomes": tm["held_missing"], "_": tm}

    with np.errstate(invalid="ignore"):
        E = Y - np.nanmean(Y, axis=1, keepdims=True)
    rb = basket_returns(Y)
    picks = [pick(ATT[w], PAIR, lowest=False) for w in range(W)]
    x = np.array([np.nanmean(E[w, p]) if len(p) and np.isfinite(E[w, p]).any() else np.nan for w, p in enumerate(picks)])
    Wt = weights(picks, Y.shape[1], PAIR)
    sim = simulate_segments(Wt, Y, seg_of, side)
    d = np.log1p(sim["r_net"]) - np.log1p(rb)
    ok2 = np.array([len(p) > 0 for p in picks]) & np.isfinite(x) & np.isfinite(d)
    est, se = nw_mean(x[ok2])
    changed, steps = seg_changes(picks, seg_of)
    T, fixed = timing_component(Wt[ok2], E[ok2]) if ok2.any() else (float("nan"), float("nan"))
    by = [float(d[ok2 & m].mean()) if (ok2 & m).any() else float("nan") for m in in_blocks]
    e2 = float(d[ok2].mean()) if ok2.any() else float("nan")
    h2 = {"stat": "mean weekly gross excess of the pair over the 5-coin basket", "estimate": est, "se": se,
          "t": est / se if se > 0 else float("nan"), "n_weeks": int(ok2.sum()), "change_weeks": changed, "change_steps": steps,
          "change_share": changed / steps, "degenerate": bool(ok2.sum() < min_weeks or changed / steps < DEGEN_CHANGE),
          "E2_value": e2, "E2": e2 > 0, "E3_by_block": by, "E3": sum(v > 0 for v in by) >= 2, "E5_timing": T,
          "E5_fixed_holdings": fixed, "E5": T > 0, "mean_turnover_per_week": float(sim["turnover"].mean()),
          "held_missing_outcomes": sim["held_missing"], "weekly_sd": float(x[ok2].std(ddof=1)) if ok2.sum() > 1 else None,
          "_": {"picks": picks, "x": x, "d": d, "ok": ok2, "rb": rb, "E": E, **sim}}

    res = {"H1": h1, "H2": h2}
    for h in HYP:
        res[h]["p_one_sided"] = _p(res[h]["t"], True)
    sig = holm({h: res[h]["p_one_sided"] for h in HYP if not res[h]["degenerate"]}, ALPHA)
    for h in HYP:
        res[h]["S"] = bool(res[h]["estimate"] > 0 and sig.get(h, False))
    h1["verdict"], h1["label"] = h1_verdict(h1)
    h2["verdict"] = h2_verdict(h2)
    return res


# ---------------------------------------------------------------- evaluation
def evaluate(panels: list[Panel], views: dict, segments=SEGMENTS, side_bps: float = 13.0, n_random: int = N_RANDOM,
             seed: int = SEED, cfg: Config | None = None, guardian: bool = True, block_edges=BLOCK_EDGES,
             min_weeks: int = MIN_WEEKS, thesis: tuple[Panel, Segment] | None = None) -> dict:
    assets, side = list(panels[0].assets), side_bps / 1e4
    if any(list(p.assets) != assets for p in panels) or assets[BTC] != "BTC":
        raise ValueError("segments have different assets, or BTC is not first")
    decs, Y, mondays, seg_of, truncated = outcomes(panels, segments)
    ATT = att_at(views, assets, mondays)
    res = score(Y, ATT, seg_of, side, block_edges, min_weeks)
    prev = np.concatenate([prev_week_return(p, d, BTC) for p, d in zip(panels, decs)])
    out = {"hypotheses": {h: {k: v for k, v in res[h].items() if k != "_"} for h in HYP},
           "weeks": len(Y), "assets": assets,
           "segments": [{"name": sg.name, "weeks": sg.weeks, "first_decision": str(_ts(sg.first_ms)),
                         "last_decision": str(_ts(sg.first_ms + (sg.weeks - 1) * WEEK_MS)),
                         "last_week_ends": str(_ts(sg.first_ms + sg.weeks * WEEK_MS)),
                         "panel_first_bar": str(_ts(p.ts[0])), "panel_last_bar": str(_ts(p.ts[-1]))}
                        for sg, p in zip(segments, panels)],
           "missing": {"outcomes": int((~np.isfinite(Y)).sum()), "att": int((~np.isfinite(ATT)).sum()),
                       "last_fill_window_bars_beyond_data": truncated},
           "descriptive": descriptive(res, Y, ATT, prev, mondays, seg_of, segments, assets, side, n_random, seed)}
    if thesis is not None:
        _, Yt, mt, st, _ = outcomes([thesis[0]], [thesis[1]])
        At = att_at(views, assets, mt)
        out["descriptive"]["thesis_period"] = {"first_decision": str(_ts(mt[0])), "last_decision": str(_ts(mt[-1])),
                                               **{a: one_coin(Yt[:, j], At[:, j], st, side) for j, a in enumerate(assets[:2])}}
    h1, h2 = res["H1"]["_"], res["H2"]["_"]
    if guardian:
        cfg = cfg or load_config()
        cand = {"H1": [[BTC] if p else [] for p in h1["pos"]], "H2": h2["picks"]}
        out["guardian_backtest"] = {sg.name: guardian_backtest(p, dec, cand, ATT, seg_of == i, cfg)
                                    for i, (sg, p, dec) in enumerate(zip(segments, panels, decs))}
    weekly = pd.DataFrame({"decision": pd.to_datetime(mondays, unit="ms"), "segment": [segments[i].name for i in seg_of],
                           **{f"ATT_{a}": ATT[:, j] for j, a in enumerate(assets)},
                           **{f"y_{a}": Y[:, j] for j, a in enumerate(assets)},
                           "H1_in_btc": h1["pos"], "H1_r_net": h1["r_net"], "btc_prev_week": prev,
                           "H2_coins": ["+".join(assets[a] for a in p) for p in h2["picks"]], "H2_x": h2["x"],
                           "H2_r_net": h2["r_net"], "H2_d": h2["d"], "basket_return": h2["rb"], "bot_week": bot_weeks(mondays)})
    return {"summary": out, "weekly": weekly}


def one_coin(y: np.ndarray, att: np.ndarray, seg_of: np.ndarray, side: float) -> dict:
    """H1's statistic and G for one coin on its own article."""
    tm = timing(y, att, seg_of, side)
    return {**slope(y, att, tm["ok"]), "G": gain(tm["r_net"], tm["pos"], tm["r"], tm["ok"]),
            "share_in_coin": float(tm["pos"][tm["ok"]].mean()) if tm["ok"].any() else None}


def descriptive(res, Y, ATT, prev, mondays, seg_of, segments, assets, side, n_random, seed) -> dict:
    h1, h2 = res["H1"]["_"], res["H2"]["_"]
    pos, ok, ok2, r = h1["pos"], h1["ok"], h2["ok"], h1["r"]
    years, yb = pd.to_datetime(mondays, unit="ms").year.to_numpy(), Y[:, BTC]
    G, e2 = res["H1"]["G"], res["H2"]["E2_value"]

    def mean(v, m):
        return float(v[m].mean()) if m.any() else None

    def group(m):
        a, b = m & ok, m & ok2
        return {"weeks": int(m.sum()), "weeks_in_btc": int((a & pos).sum()), "H1_G": gain(h1["r_net"], pos, r, a),
                "btc_mean_return_held": mean(r, a & pos), "btc_mean_return_cash": mean(r, a & ~pos),
                "H2_gross_excess": mean(h2["x"], b), "H2_net_log_excess": mean(h2["d"], b)}
    g = np.sort((h1["r_net"] - pos[ok].mean() * r)[ok])
    x = np.sort(h2["x"][ok2])
    keep = ~bot_weeks(mondays)
    m, se = nw_mean(h2["x"][ok2 & keep])
    shifts = shifted_gains(pos, yb, r, ok, seg_of, side, n_random, seed)
    elig = [np.nonzero(np.isfinite(ATT[w]))[0] for w in range(len(Y))]
    rand = random_e2(h2["picks"], elig, seg_of, PAIR, Y, h2["rb"], ok2, side, n_random, seed)
    by_coin = {}
    for j, a in enumerate(assets):
        held = np.array([j in p for p in h2["picks"]]) & np.isfinite(h2["E"][:, j])
        by_coin[a] = {"H1_statistic_on_own_article": one_coin(Y[:, j], ATT[:, j], seg_of, side),
                      "H2_weeks_held": int(held.sum()), "H2_mean_excess_when_held": mean(h2["E"][:, j], held),
                      "H2_mean_excess_all_weeks": float(np.nanmean(h2["E"][:, j]))}
    return {
        "by_segment": {sg.name: group(seg_of == i) for i, sg in enumerate(segments)},
        "by_year": {int(y): group(years == y) for y in np.unique(years)}, "by_coin": by_coin,
        "H1_with_previous_week_return": slope(yb, ATT[:, BTC], ok & np.isfinite(prev), prev),
        "H1_net_cum_log_return": float(np.log1p(h1["r_net"]).sum()),
        "H1_gross_cum_log_return": float(np.log1p(h1["r_gross"]).sum()),
        "btc_hold_cum_log_return": float(np.nansum(yb)), "H1_net_sharpe": sharpe(h1["r_net"]), "btc_hold_sharpe": sharpe(r),
        "H2_net_cum_log_return": float(np.log1p(h2["r_net"]).sum()),
        "H2_gross_cum_log_return": float(np.log1p(h2["r_gross"]).sum()),
        "basket_cum_log_return": float(np.log1p(h2["rb"]).sum()),
        "H1_percentile_of_shifts": float((shifts < G).mean() * 100), "H1_shifts_mean": float(shifts.mean()),
        "H1_shifts_p95": float(np.percentile(shifts, 95)),
        "H2_percentile_of_random_pairs": float((rand < e2).mean() * 100), "H2_random_mean": float(rand.mean()),
        "H2_random_p95": float(np.percentile(rand, 95)),
        "without_best_weeks": {"H1_G_minus_5": float(g[:-5].mean()), "H1_G_minus_10": float(g[:-10].mean()),
                               "H2_x_minus_5": float(x[:-5].mean()), "H2_x_minus_10": float(x[:-10].mean())},
        "without_bot_weeks": {"weeks_removed": int((~keep).sum()),
                              "H1": {**slope(yb, ATT[:, BTC], ok & keep), "G": gain(h1["r_net"], pos, r, ok & keep)},
                              "H2": {"estimate": m, "se": se, "t": m / se if se > 0 else None,
                                     "n_weeks": int((ok2 & keep).sum()), "E2_value": mean(h2["d"], ok2 & keep)}}}


def guardian_backtest(panel: Panel, dec: np.ndarray, cand: dict, ATT: np.ndarray, mask: np.ndarray, cfg: Config) -> dict:
    """As study 017: candidates at the decision bars, through PortfolioSim and Guardian.check with risk settings
    unchanged. Hold one week, no stop or target. A fresh $10,000 portfolio per segment."""
    bcfg = _with_strategy(cfg, hold_bars=WEEK, stop_loss_bps=1e9, take_profit_bps=1e9)
    weeks = np.nonzero(mask)[0]
    out = {"settings": {"position_fraction": bcfg.execution.position_fraction, "max_positions": bcfg.execution.max_positions,
                        "max_drawdown_frac": bcfg.risk.max_drawdown_frac,
                        "round_trip_cost_bps": bcfg.execution.round_trip_cost_bps}}
    for h in HYP:
        rows = [(int(dec[i]), a, float(ATT[w, a])) for i, w in enumerate(weeks) for a in cand[h][w]]
        c = pd.DataFrame(rows, columns=["t", "asset", "score"]).assign(direction=1, exp_ret=0.0, cls="STUDY018")
        bt = run_backtest(panel, c, bcfg, int(dec[0]), int(dec[-1]) + 1, label=f"study018_{h}")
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
def segment_panel(sg: Segment) -> Panel:
    c = load_config(overrides={"data": {"dataset": sg.dataset, "start_date": sg.lo, "end_date": sg.hi, "assets": ASSETS}})
    p = cut_panel(load_panel(c), sg)
    assert p.kind == "HISTORICAL" and p.ts[0] >= _ms(sg.lo) and p.ts[-1] < _ms(sg.hi)
    _log(f"segment {sg.name}: {len(p.ts)} bars {_ts(p.ts[0])} .. {_ts(p.ts[-1])} {p.fingerprint()}")
    return p


def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 018 has already been run; it is run once only")
    cfg = load_config()
    if cfg.execution.cost_model != "assumed" or abs(cfg.execution.round_trip_cost_bps - 26.0) > 1e-9:
        raise SystemExit("protocol fixes 26 bp round trips (assumed costs)")
    views = load_views(VIEWS, ASSETS)
    panels, tp = [segment_panel(sg) for sg in SEGMENTS], segment_panel(THESIS)
    side = cfg.execution.fee_bps + cfg.execution.assumed_side_cost_bps
    r = evaluate(panels, views, side_bps=side, n_random=N_RANDOM, cfg=cfg, thesis=(tp, THESIS))
    fps = {f"spot_{sg.name}": p.fingerprint() for sg, p in zip((*SEGMENTS, THESIS), (*panels, tp))}
    s = r["summary"] | {"fingerprints": fps | {"pageviews": views_fingerprint(VIEWS)}, "seed": SEED, "n_random": N_RANDOM,
                        "side_cost_bps": side, "protocol": "reports/study_018_protocol.md",
                        "history_2y_test_split": "not read (panel B ends 2026-04-27 00:55)",
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=_json))
    r["weekly"].to_csv(OUT / "weekly.csv", index=False)
    _log(json.dumps(s["hypotheses"], default=_json, indent=1))


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
