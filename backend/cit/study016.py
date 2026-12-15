"""Study 016 runner — implements reports/study_016_protocol.md (forward paper test of study 015's H1).

    python -m cit.study016 status          # the paper book's weeks; no return statistic
    python -m cit.study016 run --look 1    # on or after 2027-07-06, once
    python -m cit.study016 run --look 2    # on or after 2028-01-04, once, only if look 1 did not retire H1

The primary measure is unit-level on downloaded data (study 015's own code), so neither the paper book nor a
GUARDIAN halt can freeze it. The paper book `funding_pair` (cit/live/funding_pair.py) is checked for tracking.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import Panel, load_panel
from .funding import funding_fingerprint, load_funding
from .live.funding_pair import EVAL_START_MS
from .study015 import (FILL_FWD, NW_LAGS, PAIR, WEEK, WEEK_MS, _fit, _json, basket_returns, e2_value, f7_at,
                       nw_ols, pick, random_e2, simulate, weekly_outcomes, weights_pairs)

OUT = ROOT / "reports" / "study_016"
BOOK_LEDGER = ROOT / "state" / "paper" / "funding_pair" / "ledger.json"
MAIN_LEDGER = ROOT / "state" / "paper" / "ledger.json"
FIRST_MS = EVAL_START_MS                       # Monday 2027-01-04 00:00 UTC
LOOKS = {
    1: {"weeks": 26, "dataset": "forward_016a", "spot_start": "2026-12-28", "end": "2027-07-06",
        "not_before_ms": 1_814_832_000_000},   # 2027-07-06 00:00 UTC
    2: {"weeks": 52, "dataset": "forward_016b", "spot_start": "2026-12-28", "end": "2028-01-04",
        "not_before_ms": 1_830_556_800_000},   # 2028-01-04 00:00 UTC
}
MU_N = 0.004975695383473671                    # study 015 H1 E2_value (reports/study_015/summary.json), full precision
GROSS_REF = 0.009092577182152872               # study 015 H1 estimate (gross weekly excess)
Z_CRIT = 1.645
MIN_WEEKS = {1: 20, 2: 40}
DEGEN_CHANGE = 0.10
TRACK_MAX = 0.10
SEED, N_RANDOM = 16, 1000


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def decision_bars(ts: np.ndarray, first_ms: int, n_weeks: int) -> tuple[np.ndarray, int]:
    """Bar indices of the n_weeks decision Mondays plus the Monday that ends the last week, and how many bars
    of the last fill's 1-day search window lie beyond the data (study 015's rule otherwise unchanged)."""
    i0 = int(np.searchsorted(ts, first_ms))
    if i0 >= len(ts) or ts[i0] != first_ms:
        raise ValueError("first decision bar missing from the panel grid")
    idx = i0 + WEEK * np.arange(n_weeks + 1)
    if idx[-1] + 1 >= len(ts):
        raise ValueError("panel ends before the last holding week")
    assert (ts[idx] == first_ms + WEEK_MS * np.arange(n_weeks + 1)).all()
    truncated = max(0, int(idx[-1] + 1 + FILL_FWD - (len(ts) - 1)))
    return idx, truncated


def simulate_per_asset(Wt: np.ndarray, Y: np.ndarray, side: np.ndarray) -> np.ndarray:
    """study 015's `simulate` with a per-asset side cost (descriptive: study 005's measured costs)."""
    W, A = Wt.shape
    drift, r_net = np.zeros(A), np.empty(W)
    for w in range(W):
        tgt = Wt[w]
        cost = float((side * np.abs(tgt - drift)).sum())
        fin = np.isfinite(Y[w])
        v = tgt * np.where(fin, np.exp(np.where(fin, Y[w], 0.0)), 1.0)
        total = v.sum() + (1 - tgt.sum())
        r_net[w] = (1 - cost) * total - 1
        drift = v / total
    r_net[-1] = (1 + r_net[-1]) * (1 - float((side * drift).sum())) - 1
    return r_net


def _nw_mean(x: np.ndarray) -> tuple[float, float]:
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return float("nan"), float("nan")
    b, se = _fit(nw_ols, x, np.ones((len(x), 1)))
    return float(b[0]), float(se[0])


# ---------------------------------------------------------------- evaluation
def evaluate(panel: Panel, funding: dict, look: int, first_ms: int = FIRST_MS, side_bps: float = 13.0,
             n_random: int = N_RANDOM, seed: int = SEED, ledger: dict | None = None, main_ledger: dict | None = None,
             measured_bps: dict | None = None, fee_bps: float = 10.0) -> dict:
    n_weeks = LOOKS[look]["weeks"]
    assets, A = list(panel.assets), len(panel.assets)
    side = side_bps / 1e4
    dec, truncated = decision_bars(panel.ts, first_ms, n_weeks)
    Y = weekly_outcomes(panel, dec)
    with np.errstate(invalid="ignore"):
        E = Y - np.nanmean(Y, axis=1, keepdims=True)
    mondays = first_ms + WEEK_MS * np.arange(n_weeks, dtype="int64")
    F7 = f7_at(funding, assets, mondays)
    picks = [pick(F7[w], PAIR, lowest=True) for w in range(n_weeks)]
    Wt = weights_pairs(picks, A)
    sim = simulate(Wt, Y, side)
    rb = basket_returns(Y)
    with np.errstate(invalid="ignore"):
        d = np.log1p(sim["r_net"]) - np.log1p(rb)
    evaluable = np.array([len(p) > 0 for p in picks]) & np.isfinite(rb) & np.isfinite(d)
    n_eval = int(evaluable.sum())
    m = float(d[evaluable].mean()) if n_eval else float("nan")
    b, se = _fit(nw_ols, d[evaluable], np.ones((n_eval, 1))) if n_eval else (np.array([np.nan]), np.array([np.nan]))
    se0 = float(se[0])
    z = (m - MU_N) / se0 if np.isfinite(se0) and se0 > 0 else float("nan")
    changes = float(np.mean([set(picks[w]) != set(picks[w - 1]) for w in range(1, n_weeks)]))
    degenerate = bool(changes < DEGEN_CHANGE or n_eval < MIN_WEEKS[look])
    retire = bool((np.isfinite(z) and z < -Z_CRIT) or (look == 2 and m <= 0))
    if degenerate:
        verdict = "DEGENERATE"
    elif retire:
        verdict = "RETIRE"
    else:
        verdict = "CONTINUE" if look == 1 else "NOT_REJECTED"
    label = ("on track" if m > 0 else "weak") if verdict == "CONTINUE" else None

    primary = {"statistic": "m_k: mean weekly ln(1+r_net) - ln(1+r_basket), unit level", "look": look,
               "weeks": n_weeks, "evaluable_weeks": n_eval, "m": m, "se_newey_west": se0, "nw_lags": NW_LAGS,
               "mu_n_reference": MU_N, "z": z, "z_critical": -Z_CRIT, "retire_rule_m_le_0": look == 2,
               "pair_change_share": changes, "degenerate": degenerate, "verdict": verdict, "label": label,
               "net_cum_log_return": float(np.log1p(sim["r_net"]).sum()),
               "gross_cum_log_return": float(np.log1p(sim["r_gross"]).sum()),
               "basket_cum_log_return": float(np.log1p(rb[np.isfinite(rb)]).sum()),
               "mean_turnover_per_week": float(sim["turnover"].mean()), "final_exit_cost": sim["final_exit_cost"],
               "held_missing_outcomes": sim["held_missing"], "last_fill_window_bars_beyond_data": truncated,
               "missing_outcomes": int((~np.isfinite(Y)).sum()), "missing_f7": int((~np.isfinite(F7)).sum())}

    # ---- descriptive (no verdict)
    x = np.array([np.nanmean(E[w, p]) if len(p) and np.isfinite(E[w, p]).any() else np.nan
                  for w, p in enumerate(picks)])
    xm, xse = _nw_mean(x)
    desc: dict = {"gross_excess": {"mean": xm, "se_newey_west": xse,
                                   "t_vs_0": xm / xse if xse > 0 else None,
                                   "t_vs_study015": (xm - GROSS_REF) / xse if xse > 0 else None}}
    elig = [np.nonzero(np.isfinite(F7[w]))[0] for w in range(n_weeks)]
    rand = random_e2("H1", Y, rb, side, n_random, seed, eligible=elig)
    e2 = e2_value("H1", sim["r_net"], rb)
    desc["random_pairs"] = {"n": n_random, "seed": seed, "E2_all_weeks": e2, "percentile": float((rand < e2).mean() * 100),
                            "p95": float(np.percentile(rand, 95)), "mean": float(rand.mean())}
    if "BNB" in assets:
        desc["bnb"] = bnb_checks(assets, picks, E, F7)
    if measured_bps:
        sv = np.array([(fee_bps + measured_bps[a]) / 1e4 for a in assets])
        r_meas = simulate_per_asset(Wt, Y, sv)
        with np.errstate(invalid="ignore"):
            dm = np.log1p(r_meas) - np.log1p(rb)
        desc["measured_costs"] = {"side_cost_bps": {a: float(v * 1e4) for a, v in zip(assets, sv)},
                                  "m": float(dm[evaluable].mean()) if n_eval else None}
    else:
        desc["measured_costs"] = "study 005 has not reported; not computed"
    tracking = track(ledger, assets, mondays, picks, F7, sim["r_net"]) if ledger else {"state": "NO_PAPER_LEDGER"}
    context = {"basket_cum_log_return": primary["basket_cum_log_return"]}
    if main_ledger:
        context["memory_match"] = paper_window(main_ledger, int(mondays[0]), int(mondays[-1] + WEEK_MS))

    weekly = pd.DataFrame({"monday": pd.to_datetime(mondays, unit="ms"), "pair": ["+".join(assets[a] for a in p)
                                                                                 for p in picks],
                           "x_gross_excess": x, "r_net": sim["r_net"], "r_basket": rb, "d": d,
                           "evaluable": evaluable, "turnover": sim["turnover"],
                           **{f"F7_{a}": F7[:, j] for j, a in enumerate(assets)}})
    return {"summary": {"primary": primary, "descriptive": desc, "tracking": tracking, "context": context,
                        "first_decision": str(pd.Timestamp(int(mondays[0]), unit="ms")),
                        "last_decision": str(pd.Timestamp(int(mondays[-1]), unit="ms"))},
            "weekly": weekly}


def bnb_checks(assets: list[str], picks: list[list[int]], E: np.ndarray, F7: np.ndarray) -> dict:
    """As reports/study_015/posthoc_bnb_check.txt, now pre-registered as descriptive."""
    b = assets.index("BNB")
    W = len(picks)
    with_b = [w for w, p in enumerate(picks) if b in p]
    without = [w for w in range(W) if w not in with_b]
    out = {"weeks_with_bnb": len(with_b), "weeks": W,
           "bnb_excess_when_held": float(np.nanmean(E[with_b, b])) if with_b else None,
           "bnb_excess_when_not_held": float(np.nanmean(E[without, b])) if without else None}
    pairs = [(w, [a for a in picks[w] if a != b]) for w in with_b]
    o = np.array([E[w, rest[0]] - np.nanmean(np.delete(E[w], [b])) for w, rest in pairs if rest])
    o = o[np.isfinite(o)]
    out["second_coin_minus_random_non_bnb"] = (
        {"mean": float(o.mean()), "plain_t": float(o.mean() / (o.std(ddof=1) / np.sqrt(len(o))))}
        if len(o) > 2 and o.std(ddof=1) > 0 else None)
    x7 = []
    for w in range(W):
        f = F7[w].copy()
        f[b] = np.nan
        p = pick(f, 1, lowest=True)
        x7.append(E[w, p[0]] - np.nanmean(np.delete(E[w], [b])) if p else np.nan)
    mm, se = _nw_mean(np.array(x7))
    out["lowest_funding_non_bnb_minus_non_bnb_mean"] = {"mean": mm, "nw_t": mm / se if se > 0 else None}
    return out


def track(ledger: dict, assets: list[str], mondays: np.ndarray, picks: list[list[int]], F7: np.ndarray,
          r_net: np.ndarray) -> dict:
    """The paper book against the study code: pair match, MISSED/LATE, live prints, GUARDIAN, paper returns."""
    pos = {int(m): w for w, m in enumerate(mondays)}
    weeks = [wk for wk in ledger.get("weeks", []) if wk.get("phase") == "EVALUATION" and int(wk["monday_ms"]) in pos]
    decided = [wk for wk in weeks if wk["status"] == "DECIDED"]
    mism, f7_diff = [], []
    for wk in decided:
        w = pos[int(wk["monday_ms"])]
        if set(wk["pair"]) != {assets[a] for a in picks[w]}:
            mism.append(str(pd.Timestamp(int(wk["monday_ms"]), unit="ms").date()))
        prints = {a: (np.array([p[0] for p in wk["prints"].get(a, [])], dtype="int64"),
                      np.array([p[1] for p in wk["prints"].get(a, [])], dtype=float)) for a in assets}
        live = f7_at(prints, assets, np.array([int(wk["monday_ms"])], dtype="int64"))[0]
        same_nan = np.isnan(live) == np.isnan(F7[w])
        diff = np.where(np.isfinite(live) & np.isfinite(F7[w]), np.abs(live - F7[w]), 0.0)
        f7_diff.append(float(diff.max()) if same_nan.all() else float("inf"))
    share = len(mism) / len(decided) if decided else None
    lo, hi = int(mondays[0]), int(mondays[-1] + WEEK_MS)
    rej = Counter()
    for dct in ledger.get("decisions", []):
        if lo <= int(dct.get("ts", 0)) < hi and dct.get("status") == "REJECTED":
            for r in str(dct.get("reasons", "")).split(";"):
                if r:
                    rej[r] += 1
    trades = [t for t in ledger.get("trades", []) if lo <= int(t["entry_ts"]) < hi]
    eq = {int(wk["monday_ms"]): wk.get("equity_at_decision") for wk in decided}
    paper_r, unit_r = [], []
    for m, w in pos.items():
        if m in eq and m + WEEK_MS in eq and eq[m]:
            paper_r.append(eq[m + WEEK_MS] / eq[m] - 1)
            unit_r.append(float(r_net[w]))
    pr, ur = np.array(paper_r), np.array(unit_r)
    return {"state": "TRACKING_FAIL" if share is not None and share > TRACK_MAX else
            ("PASS" if share is not None else "NO_DECIDED_WEEKS"),
            "decided_weeks": len(decided), "missed_weeks": sum(wk["status"] == "MISSED" for wk in weeks),
            "late_weeks": sum(bool(wk.get("late")) for wk in decided), "pair_mismatch_share": share,
            "pair_mismatch_weeks": mism, "max_abs_f7_difference_live_vs_dataset": max(f7_diff) if f7_diff else None,
            "guardian_rejections": dict(rej), "halted_reason": ledger.get("halted_reason"),
            "trades": len(trades), "fees_usd": float(sum(t["fees"] for t in trades)),
            "paper_weekly_returns": {"n": len(pr), "mean_paper": float(pr.mean()) if len(pr) else None,
                                     "mean_unit": float(ur.mean()) if len(ur) else None,
                                     "correlation": float(np.corrcoef(pr, ur)[0, 1]) if len(pr) > 2 and pr.std() > 0
                                     and ur.std() > 0 else None},
            "archived_shakedown": ledger.get("archived", [])}


def paper_window(led: dict, lo: int, hi: int) -> dict:
    """Context: the main paper strategy over the same weeks (equity at the first and last points inside)."""
    pts = [p for p in led.get("equity_curve", []) if lo <= int(p[0]) <= hi]
    trades = [t for t in led.get("trades", []) if lo <= int(t["entry_ts"]) < hi]
    return {"strategy": led.get("strategy"), "points": len(pts),
            "return": (pts[-1][1] / pts[0][1] - 1) if len(pts) > 1 and pts[0][1] else None, "trades": len(trades)}


# ---------------------------------------------------------------- commands
def run(look: int, now_ms: int | None = None, out=OUT, book_ledger=BOOK_LEDGER, main_ledger=MAIN_LEDGER,
        panel: Panel | None = None, funding: dict | None = None, n_random: int = N_RANDOM) -> dict:
    if look not in LOOKS:
        raise SystemExit("look must be 1 or 2")
    L = LOOKS[look]
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if now_ms < L["not_before_ms"]:
        raise SystemExit(f"look {look} may not run before {pd.Timestamp(L['not_before_ms'], unit='ms').date()} "
                         "(reports/study_016_protocol.md)")
    dest = out / f"look{look}"
    if (dest / "summary.json").exists():
        raise SystemExit(f"study 016 look {look} has already been run; each look runs once only")
    if look == 2:
        prev = out / "look1" / "summary.json"
        if not prev.exists():
            raise SystemExit("look 2 needs look 1 first")
        if json.loads(prev.read_text())["primary"]["verdict"] == "RETIRE":
            raise SystemExit("look 1 retired H1; look 2 does not run")
    cfg = load_config(overrides={"data": {"dataset": L["dataset"], "start_date": L["spot_start"], "end_date": L["end"]}})
    if cfg.execution.cost_model != "assumed" or abs(cfg.execution.round_trip_cost_bps - 26.0) > 1e-9:
        raise SystemExit("protocol fixes 13 bp per side (assumed costs) for the primary measure")
    fp = {}
    if panel is None:
        panel = load_panel(cfg)
        fp["spot"] = panel.fingerprint()
    if funding is None:
        funding = load_funding(L["dataset"], cfg.data.assets)
        fp["funding"] = funding_fingerprint(L["dataset"])
    led = json.loads(book_ledger.read_text()) if book_ledger.exists() else None
    mled = json.loads(main_ledger.read_text()) if main_ledger.exists() else None
    try:
        from .costs import study005_costs
        measured = study005_costs()
    except Exception:
        measured = None
    side = cfg.execution.fee_bps + cfg.execution.assumed_side_cost_bps
    r = evaluate(panel, funding, look, side_bps=side, n_random=n_random, ledger=led, main_ledger=mled,
                 measured_bps=measured, fee_bps=cfg.execution.fee_bps)
    s = r["summary"] | {"fingerprints": fp, "seed": SEED, "n_random": n_random, "side_cost_bps": side,
                        "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "protocol": "reports/study_016_protocol.md"}
    dest.mkdir(parents=True, exist_ok=True)
    r["weekly"].to_csv(dest / "weekly.csv", index=False)
    (dest / "summary.json").write_text(json.dumps(s, indent=2, default=_json))
    p = s["primary"]
    _log(f"look {look}: m {p['m']:.5f} (reference {MU_N:.5f}), z {p['z']:.2f} -> {p['verdict']}"
         + (f" ({p['label']})" if p["label"] else "") + f"; tracking {s['tracking']['state']}")
    return s


def status(book_ledger=BOOK_LEDGER) -> dict:
    """Weeks recorded, MISSED and LATE weeks and the decisions logged. No return statistic (protocol)."""
    if not book_ledger.exists():
        info = {"state": "no ledger yet", "hint": "[funding_pair] enabled = true in config/default.toml, then restart "
                                                  "the paper loop and the API"}
        print(json.dumps(info, indent=1))
        return info
    led = json.loads(book_ledger.read_text())
    weeks = led.get("weeks", [])
    last = next((w for w in reversed(weeks) if w["status"] == "DECIDED"), None)
    info = {"phase": led.get("phase"), "started": _d(led.get("started_at_ms")), "last_bar": _d(led.get("last_bar_ts")),
            "weeks": dict(Counter(f"{w['phase']} {w['status']}" for w in weeks)),
            "late": sum(bool(w.get("late")) for w in weeks),
            "last_decision": None if last is None else {
                "monday": _d(last["monday_ms"]), "pair": last["pair"], "kept": last["kept"], "sold": last["sold"],
                "guardian": [f"{g['asset']} {g['status']} {g['reasons']}".strip() for g in last.get("guardian", [])]},
            "holding": [p["asset"] for p in led.get("open_positions", [])],
            "halted_reason": led.get("halted_reason"), "errors": led.get("errors"), "last_error": led.get("last_error"),
            "looks": {k: _d(v["not_before_ms"]) for k, v in LOOKS.items()}}
    print(json.dumps(info, indent=1))
    return info


def _d(ms) -> str | None:
    return None if ms is None else str(pd.Timestamp(int(ms), unit="ms"))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="cit.study016")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--look", type=int, required=True, choices=[1, 2])
    a = ap.parse_args(argv)
    if a.cmd == "status":
        status()
    else:
        run(a.look)


if __name__ == "__main__":
    main()
