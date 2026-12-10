"""Study 009 runner — implements reports/study_009_protocol.md exactly.

    python -m cit.study009 search     # Part A (confirmatory) + Part B; selection on DEV only
    python -m cit.study009 validate   # the single validation check of the selected configuration
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time
from math import erf, exp, sqrt

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.momentum import momentum_features
from .engines.orderflow import TOX_N, TOX_WINDOW, toxicity, toxicity_pct
from .splits import make_splits

OUT = ROOT / "reports" / "study_009"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
HORIZONS = (12, 48, 288)
QUANTILES = (0.80, 0.90, 0.95)
EMBARGO = TOX_WINDOW + max(HORIZONS)
MIN_START = max(TOX_N) + TOX_WINDOW + 7
PART_A = {"A1_vpin_4h": {"n": 48, "q": 0.90, "H": 48}}
DAY_MS = 86_400_000


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def grid() -> list[dict]:
    return [{"n": n, "q": q, "H": H} for n, q, H in itertools.product(TOX_N, QUANTILES, HORIZONS)]


def clustered_ols(y: np.ndarray, X: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS coefficients and CR1 cluster-robust standard errors."""
    N, K = X.shape
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ (X.T @ y)
    e = y - X @ beta
    _, inv = np.unique(groups, return_inverse=True)
    G = inv.max() + 1
    S = np.zeros((G, K))
    np.add.at(S, inv, X * e[:, None])
    meat = S.T @ S
    V = (G / (G - 1)) * ((N - 1) / (N - K)) * XtX_inv @ meat @ XtX_inv
    return beta, np.sqrt(np.diag(V))


def forward_log_vol_ratio(r: np.ndarray, sigma: np.ndarray, H: int) -> np.ndarray:
    """y(t) = ln( sqrt(mean r^2 over t+1..t+H) / sigma_t ); NaN where any of those returns is missing."""
    r2 = r ** 2
    cs = np.vstack([np.zeros((1, r.shape[1])), np.nancumsum(r2, axis=0)])
    cnt = np.vstack([np.zeros((1, r.shape[1])), np.cumsum(np.isfinite(r2), axis=0)])
    T = len(r)
    y = np.full(r.shape, np.nan)
    t = np.arange(T - H)
    s = cs[t + H + 1] - cs[t + 1]
    ok = (cnt[t + H + 1] - cnt[t + 1]) == H
    with np.errstate(invalid="ignore", divide="ignore"):
        y[t] = np.where(ok, np.log(np.sqrt(s / H) / sigma[t]), np.nan)
    return y


class Evaluator:
    def __init__(self, panel):
        self.panel = panel
        lc = np.log(panel.close)
        self.r = np.vstack([np.full((1, lc.shape[1]), np.nan), np.diff(lc, axis=0)])
        mf = momentum_features(panel)
        self.sigma, self.lrx, self.lvx = mf.sigma, None, None
        with np.errstate(divide="ignore", invalid="ignore"):
            self.lrx, self.lvx = np.log(mf.rx), np.log(mf.vx)
        self.pct = {n: toxicity_pct(toxicity(panel, n)) for n in TOX_N}
        self.y = {H: forward_log_vol_ratio(self.r, self.sigma, H) for H in HORIZONS}
        cfg = dataclasses.replace(load_config().splits, embargo_bars=EMBARGO)
        self.sp = make_splits(len(panel.ts), cfg, MIN_START)

    def evaluate(self, c: dict, ranges: list[tuple[int, int]]) -> dict:
        H, A = c["H"], self.panel.close.shape[1]
        rows = []
        for a0, b0 in ranges:
            t = np.arange(a0, b0 - H)
            t = t[t % H == 0]
            for a in range(A):
                rows.append(np.column_stack([t, np.full(len(t), a)]))
        ta = np.vstack(rows)
        t, a = ta[:, 0], ta[:, 1]
        y, lrx, lvx, p = self.y[H][t, a], self.lrx[t, a], self.lvx[t, a], self.pct[c["n"]][t, a]
        ok = np.isfinite(y) & np.isfinite(lrx) & np.isfinite(lvx) & np.isfinite(p)
        t, a, y, lrx, lvx, p = t[ok], a[ok], y[ok], lrx[ok], lvx[ok], p[ok]
        D = (p >= c["q"]).astype(float)
        X = np.column_stack([(a[:, None] == np.arange(A)).astype(float), lrx, lvx, D])
        days = self.panel.ts[t] // DAY_MS
        beta, se = clustered_ols(y, X, days)
        cc, sc = beta[-1], se[-1]
        return {"n_obs": int(len(y)), "n_high": int(D.sum()), "clusters": int(len(np.unique(days))),
                "c": float(cc), "se": float(sc), "t": float(cc / sc) if sc > 0 else None,
                "vol_uplift_pct": float((exp(cc) - 1) * 100), "beta_ln_rx": float(beta[A]), "beta_ln_vx": float(beta[A + 1])}


def select(dev_only: pd.DataFrame) -> dict:
    assert not any(c.startswith("val_") for c in dev_only.columns), "selection must not see validation data"
    ok = dev_only[dev_only["dev_t"].notna()]
    best = ok.sort_values(["dev_t", "H", "n"], ascending=[False, True, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best.items()}


def search() -> None:
    panel = load_panel(load_config(overrides={"data": DATA}))
    OUT.mkdir(parents=True, exist_ok=True)
    _log(f"panel {len(panel.assets)} x {len(panel.ts)} {panel.kind} fingerprint {panel.fingerprint()}")
    ev = Evaluator(panel)
    dev, val = ev.sp["dev"], ev.sp["val"]
    meta = {"fingerprint": panel.fingerprint(), "embargo_bars": EMBARGO,
            **{k: [s.start, s.end] for k, s in ev.sp.items()},
            "dates": {k: [time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.start] / 1000)),
                          time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.end - 1] / 1000))]
                      for k, s in ev.sp.items()}}
    part_a = {}
    for name, c in PART_A.items():
        r = ev.evaluate(c, [(dev.start, dev.end), (val.start, val.end)])
        p = None if r["t"] is None else 0.5 * (1 - erf(r["t"] / sqrt(2)))
        part_a[name] = {"config": c, **r, "p_one_sided": p, "pass": bool(p is not None and r["c"] > 0 and p < 0.05)}
    rows = []
    for c in grid():
        rec = dict(c)
        for nm, s in (("dev", dev), ("val", val)):
            rec.update({f"{nm}_{k}": v for k, v in ev.evaluate(c, [(s.start, s.end)]).items()})
        rows.append(rec)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "part_a.json").write_text(json.dumps(part_a, indent=2, default=float))
    (OUT / "splits.json").write_text(json.dumps(meta, indent=2))
    sel = select(res[[c for c in res.columns if not c.startswith("val_")]])
    (OUT / "selection.json").write_text(json.dumps({
        "selected": sel, "configs_searched": len(res), "rule": "max dev cluster-robust t of c",
        "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, default=float))
    _log("Part A: " + json.dumps({k: (v["c"], v["t"], v["pass"]) for k, v in part_a.items()}))
    _log(f"selected: {sel}")


def validate() -> None:
    if (OUT / "validation.json").exists():
        raise SystemExit("validation already done; it is run once only")
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    row = res[(res["n"] == sel["n"]) & (res["q"] == sel["q"]) & (res["H"] == sel["H"])].iloc[0]
    s1 = bool(pd.notna(row["val_t"]) and row["val_t"] > 1.96)
    s2 = bool(row["val_vol_uplift_pct"] >= 10.0)
    out = {"selected": {k: sel[k] for k in ("n", "q", "H")},
           "validation": {k.removeprefix("val_"): row[k] for k in row.index if k.startswith("val_")},
           "criteria": {"S1_statistical": s1, "S2_economic_10pct": s2},
           "test_split": "ELIGIBLE FOR ONE CONFIRMATION RUN" if (s1 and s2) else "SEALED"}
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out, default=float))


if __name__ == "__main__":
    {"search": search, "validate": validate}[sys.argv[1] if len(sys.argv) > 1 else "search"]()
