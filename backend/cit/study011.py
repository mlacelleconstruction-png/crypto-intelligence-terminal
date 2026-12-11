"""Study 011 runner — implements reports/study_011_protocol.md exactly.

    python -m cit.study011 run    # once only: F1/F2 on forward data never used by any study
"""
from __future__ import annotations

import json
import sys
import time
from math import erf, exp, sqrt

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.momentum import momentum_features
from .engines.orderflow import TOX_N, toxicity, toxicity_pct
from .study009 import DAY_MS, HORIZONS, Evaluator, clustered_ols, forward_log_vol_ratio, grid

OUT = ROOT / "reports" / "study_011"
DATA = {"dataset": "forward_2026q4", "start_date": "2026-08-19", "end_date": "2026-12-11"}
EVAL_FROM_MS = 1_789_862_400_000          # 2026-09-20 00:00 UTC: first bar after history_2y
F = {"F1_replication": {"n": 288, "q": 0.90, "H": 12}, "F2_economic": {"n": 288, "q": 0.90, "H": 48}}
ECON_MIN = 10.0                            # F2: exp(c) - 1 >= 10 %


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def p_one_sided(t: float | None) -> float:
    return 1.0 if t is None else 0.5 * (1 - erf(t / sqrt(2)))


def holm(p: dict[str, float], alpha: float = 0.05) -> dict[str, bool]:
    out, k = {}, len(p)
    for i, (name, pv) in enumerate(sorted(p.items(), key=lambda kv: kv[1])):
        if pv < alpha / (k - i):
            out[name] = True
        else:                                       # step-down: everything after a failure fails
            for rest, _ in sorted(p.items(), key=lambda kv: kv[1])[i:]:
                out[rest] = False
            break
    return out


def evaluator(panel) -> Evaluator:
    """Study 009's Evaluator with its features, without study 009's splits (range is given here)."""
    ev = Evaluator.__new__(Evaluator)
    ev.panel = panel
    lc = np.log(panel.close)
    ev.r = np.vstack([np.full((1, lc.shape[1]), np.nan), np.diff(lc, axis=0)])
    mf = momentum_features(panel)
    ev.sigma = mf.sigma
    with np.errstate(divide="ignore", invalid="ignore"):
        ev.lrx, ev.lvx = np.log(mf.rx), np.log(mf.vx)
    ev.pct = {n: toxicity_pct(toxicity(panel, n)) for n in TOX_N}
    ev.y = {H: forward_log_vol_ratio(ev.r, ev.sigma, H) for H in HORIZONS}
    return ev


def per_asset(ev: Evaluator, c: dict, lo: int, hi: int) -> list[dict]:
    H, out = c["H"], []
    t0 = np.arange(lo, hi - H)
    t0 = t0[t0 % H == 0]
    for a, name in enumerate(ev.panel.assets):
        y, lrx, lvx, p = (ev.y[H][t0, a], ev.lrx[t0, a], ev.lvx[t0, a], ev.pct[c["n"]][t0, a])
        ok = np.isfinite(y) & np.isfinite(lrx) & np.isfinite(lvx) & np.isfinite(p)
        D = (p[ok] >= c["q"]).astype(float)
        if D.sum() < 2:
            out.append({"asset": name, "n_obs": int(ok.sum()), "n_high": int(D.sum()), "c": None, "t": None})
            continue
        X = np.column_stack([np.ones(ok.sum()), lrx[ok], lvx[ok], D])
        beta, se = clustered_ols(y[ok], X, ev.panel.ts[t0[ok]] // DAY_MS)
        out.append({"asset": name, "n_obs": int(ok.sum()), "n_high": int(D.sum()), "c": float(beta[-1]),
                    "t": float(beta[-1] / se[-1]), "vol_uplift_pct": float((exp(beta[-1]) - 1) * 100)})
    return out


def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 011 has already been run; it is run once only")
    panel = load_panel(load_config(overrides={"data": DATA}))
    lo = int(np.searchsorted(panel.ts, EVAL_FROM_MS))
    hi = len(panel.ts)
    assert panel.ts[lo] == EVAL_FROM_MS and lo >= max(TOX_N) + 8640 + 1, "warm-up must precede 2026-09-20"
    _log(f"panel {panel.fingerprint()}: {len(panel.ts)} bars, evaluation bars {lo}..{hi - 1} "
         f"({pd.Timestamp(int(panel.ts[lo]), unit='ms')} .. {pd.Timestamp(int(panel.ts[-1]), unit='ms')})")
    ev = evaluator(panel)
    OUT.mkdir(parents=True, exist_ok=True)
    res = {k: ev.evaluate(c, [(lo, hi)]) | c for k, c in F.items()}
    for k in res:
        res[k]["p_one_sided"] = p_one_sided(res[k]["t"])
    sig = holm({k: r["p_one_sided"] for k, r in res.items()})
    f1, f2 = res["F1_replication"], res["F2_economic"]
    verdict = {
        "F1_pass": bool(f1["c"] > 0 and sig["F1_replication"]),
        "F2_pass": bool(f2["c"] > 0 and sig["F2_economic"] and f2["vol_uplift_pct"] >= ECON_MIN),
        "holm_significant": sig,
    }
    desc = pd.DataFrame([ev.evaluate(c, [(lo, hi)]) | c for c in grid()])
    desc.to_csv(OUT / "grid_descriptive.csv", index=False)
    assets = {k: per_asset(ev, c, lo, hi) for k, c in F.items()}
    s = {"hypotheses": res, "verdict": verdict, "per_asset_descriptive": assets,
         "fingerprint": panel.fingerprint(), "eval_from": "2026-09-20T00:00Z",
         "eval_to_last_bar": str(pd.Timestamp(int(panel.ts[-1]), unit="ms")),
         "history_2y_test_split": "SEALED", "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=float))
    _log(json.dumps({"hypotheses": res, "verdict": verdict}, default=float, indent=1))


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
