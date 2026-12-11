"""Study 012 runner — implements reports/study_012_protocol.md exactly.

    python -m cit.study012 run    # once only; unseals history_2y's test split (study 009 splits)
"""
from __future__ import annotations

import dataclasses
import json
import sys
import time

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .backtest.metrics import drawdown
from .config import ROOT, load_config
from .data.store import load_panel
from .engines.guardian import TOX_VETO_Q, toxicity_pct_288
from .pipeline import RUNS_DIR
from .splits import make_splits, record_test_unseal
from .strategies import random_candidates
from . import study009, study011

OUT = ROOT / "reports" / "study_012"
K, N_CAND, HORIZONS, PRIMARY_H = 100, 2000, (48, 12), 48
BOOT, ES_Q, MIN_REL, GUARD_BPS = 2000, 0.05, 0.10, 2.0
DAY_MS = 86_400_000


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def cfg_for(data: dict, H: int, veto: bool):
    k = (H / 6) ** 0.5
    return load_config(overrides={"data": data, "risk": {"toxicity_veto": veto},
                                  "strategy": {"hold_bars": H, "stop_loss_bps": round(80 * k, 1),
                                               "take_profit_bps": round(120 * k, 1), "allow_short": False}})


def candidates(panel, lo: int, hi: int, seed: int) -> pd.DataFrame:
    return random_candidates(N_CAND, lo, hi, len(panel.assets), False, seed)


def placebo(panel, cands: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, dict]:
    """Remove, per asset, as many candidates as R would veto, chosen uniformly at random."""
    pct = toxicity_pct_288(panel)
    p = pct[cands["t"].to_numpy(), cands["asset"].to_numpy()]
    high = np.isfinite(p) & (p >= TOX_VETO_Q)
    rng = np.random.default_rng(10_000 + seed)
    drop, m = [], {}
    a_all = cands["asset"].to_numpy()
    for a in range(len(panel.assets)):
        idx = np.nonzero(a_all == a)[0]
        m[a] = int(high[idx].sum())
        if m[a]:
            drop.extend(rng.choice(idx, m[a], replace=False).tolist())
    keep = np.ones(len(cands), bool)
    keep[drop] = False
    return cands[keep], {"matched": m, "high": int(high.sum()), "unavailable": int((~np.isfinite(p)).sum())}


def es(r: np.ndarray, w: np.ndarray | None = None) -> float:
    """Expected shortfall: weighted mean of the worst ES_Q share of r (fractional at the cut)."""
    o = np.argsort(r, kind="stable")
    r = r[o]
    w = np.ones(len(r)) if w is None else w[o].astype(float)
    k = ES_Q * w.sum()
    cw = np.cumsum(w)
    full = cw <= k
    s = float((r[full] * w[full]).sum())
    rem = k - (cw[full][-1] if full.any() else 0.0)
    if rem > 0:
        s += rem * r[np.argmax(~full)]
    return s / k


def boot_delta(rA, dA, rB, dB, days: np.ndarray, reps: int = BOOT, seed: int = 0) -> np.ndarray:
    """Day-block bootstrap of ES(A) - ES(B); the same resampled days for both arms."""
    rng = np.random.default_rng(seed)
    pos = {d: i for i, d in enumerate(days)}
    iA, iB = np.array([pos[d] for d in dA]), np.array([pos[d] for d in dB])
    out = np.empty(reps)
    for b in range(reps):
        cnt = np.bincount(rng.integers(0, len(days), len(days)), minlength=len(days))
        out[b] = es(rA, cnt[iA]) - es(rB, cnt[iB])
    return out


def run_arms(panel, data: dict, lo: int, hi: int, label: str) -> dict:
    out = {}
    for H in HORIZONS:
        cfg_off, cfg_on = cfg_for(data, H, False), cfg_for(data, H, True)
        rows, seeds = [], []
        t0 = time.time()
        for s in range(K):
            c = candidates(panel, lo, hi, s)
            pc, info = placebo(panel, c, s)
            arms = {"NONE": (cfg_off, c), "R": (cfg_on, c), "PLACEBO": (cfg_off, pc)}
            for arm, (cfg, cc) in arms.items():
                res = run_backtest(panel, cc, cfg, lo, hi, f"s012_{arm}")
                tr = res.trades
                vetoed = int(res.decisions["reasons"].str.contains("high_toxicity").sum()) if len(res.decisions) else 0
                seeds.append({"H": H, "seed": s, "arm": arm, "trades": len(tr), "vetoed_decisions": vetoed,
                              "candidates": len(cc), "high_candidates": info["high"],
                              "pct_unavailable": info["unavailable"],
                              "max_dd_pct": float(drawdown(res.equity).min() * 100),
                              "net_pnl": float(res.equity[-1] - res.starting_capital)})
                if len(tr):
                    rows.append(pd.DataFrame({"H": H, "seed": s, "arm": arm, "asset": tr["asset"],
                                              "r_bps": (tr["net_pnl"] / tr["notional"]).to_numpy() * 1e4,
                                              "day": tr["entry_ts"].to_numpy() // DAY_MS,
                                              "stop": (tr["exit_reason"] == "STOP").to_numpy()}))
            if s % 20 == 19:
                _log(f"{label} H={H}: {s + 1}/{K} seeds ({time.time() - t0:.0f}s)")
        out[H] = (pd.concat(rows, ignore_index=True), pd.DataFrame(seeds))
    return out


def summarise(trades: pd.DataFrame, seeds: pd.DataFrame, panel, lo: int, hi: int, H: int) -> dict:
    days = np.unique(panel.ts[lo:hi] // DAY_MS)
    arm = {a: trades[trades["arm"] == a] for a in ("NONE", "R", "PLACEBO")}
    d = {}
    for a, t in arm.items():
        sd = seeds[seeds["arm"] == a]
        d[a] = {"trades": int(len(t)), "mean_bps": float(t["r_bps"].mean()), "sd_bps": float(t["r_bps"].std()),
                "es5_bps": es(t["r_bps"].to_numpy()), "stop_rate": float(t["stop"].mean()),
                "max_dd_mean_pct": float(sd["max_dd_pct"].mean()), "max_dd_p95_pct": float(sd["max_dd_pct"].quantile(0.05)),
                "net_pnl_mean": float(sd["net_pnl"].mean()),
                "es5_by_asset": {k: es(g["r_bps"].to_numpy()) for k, g in t.groupby("asset")}}
    R, P = arm["R"], arm["PLACEBO"]
    delta = d["R"]["es5_bps"] - d["PLACEBO"]["es5_bps"]
    bd = boot_delta(R["r_bps"].to_numpy(), R["day"].to_numpy(), P["r_bps"].to_numpy(), P["day"].to_numpy(), days)
    sR = seeds[seeds["arm"] == "R"]
    return {"H": H, "arms": d, "delta_es5_bps": float(delta), "boot_p_one_sided": float((bd <= 0).mean()),
            "boot_ci90": [float(np.percentile(bd, 5)), float(np.percentile(bd, 95))],
            "rel_improvement": float(delta / abs(d["PLACEBO"]["es5_bps"])),
            "mean_diff_bps": float(d["R"]["mean_bps"] - d["PLACEBO"]["mean_bps"]),
            "candidates_high_share": float(sR["high_candidates"].sum() / sR["candidates"].sum()),
            "pct_unavailable": int(sR["pct_unavailable"].sum()), "days": int(len(days))}


def passes(s: dict) -> dict:
    p1 = s["delta_es5_bps"] > 0 and s["boot_p_one_sided"] < 0.05
    p2 = s["rel_improvement"] >= MIN_REL
    g = s["mean_diff_bps"] >= -GUARD_BPS
    return {"tail_significant": bool(p1), "tail_at_least_10pct": bool(p2), "guardrail": bool(g), "pass": bool(p1 and p2 and g)}


def _dump(name: str, res: dict, panel, lo: int, hi: int) -> dict:
    summ = {}
    for H, (tr, sd) in res.items():
        tr.to_parquet(OUT / f"{name}_H{H}_trades.parquet")
        sd.to_csv(OUT / f"{name}_H{H}_seeds.csv", index=False)
        summ[H] = summarise(tr, sd, panel, lo, hi, H)
        summ[H]["criteria"] = passes(summ[H])
        _log(f"{name} H={H}: " + json.dumps({k: v for k, v in summ[H].items() if k != "arms"}, default=float))
    return summ


def run() -> None:
    if (OUT / "primary.json").exists():
        raise SystemExit("study 012 has already been run; it is run once only")
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config(overrides={"data": study009.DATA})
    panel = load_panel(cfg)
    sp = make_splits(len(panel.ts), dataclasses.replace(cfg.splits, embargo_bars=study009.EMBARGO), study009.MIN_START)
    te = sp["test"]
    _log(f"history_2y {panel.fingerprint()}: test split bars {te.start}..{te.end - 1} "
         f"({pd.Timestamp(int(panel.ts[te.start]), unit='ms')} .. {pd.Timestamp(int(panel.ts[te.end - 1]), unit='ms')})")
    seal = record_test_unseal(RUNS_DIR / "test_seal.json", "study012", cfg_for(study009.DATA, PRIMARY_H, True).hash(),
                              panel.fingerprint())
    prim = _dump("test", run_arms(panel, study009.DATA, te.start, te.end, "test"), panel, te.start, te.end)
    verdict = {"P1_H48": prim[48]["criteria"]["pass"], "P2_H12": prim[12]["criteria"]["pass"]}
    (OUT / "primary.json").write_text(json.dumps({"test_split": [te.start, te.end], "seal": seal,
                                                   "fingerprint": panel.fingerprint(), "verdict": verdict,
                                                   "results": prim}, indent=2, default=float))
    _log(f"PRIMARY VERDICT {verdict}")
    lo, hi = sp["dev"].start, sp["val"].end
    devval = _dump("devval", run_arms(panel, study009.DATA, lo, hi, "dev+val"), panel, lo, hi)
    fp = load_panel(load_config(overrides={"data": study011.DATA}))
    flo = int(np.searchsorted(fp.ts, study011.EVAL_FROM_MS))
    fwd = _dump("forward", run_arms(fp, study011.DATA, flo, len(fp.ts), "forward"), fp, flo, len(fp.ts))
    (OUT / "summary.json").write_text(json.dumps({"verdict": verdict, "primary": prim, "descriptive_devval": devval,
                                                  "descriptive_forward": fwd,
                                                  "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                                                 indent=2, default=float))
    _log("done")


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
