"""Study 004 runner — implements reports/study_004_protocol.md exactly.

    python -m cit.study004 search     # Part A (confirmatory) + Part B search; selection on DEV only
    python -m cit.study004 validate   # single validation check + backtest of the selection
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time
from math import erf, sqrt

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.momentum import BREAKOUT_N, GATES, LOOKBACKS, momentum_features, signal_mask
from .evaluation import cross_sectional_mean
from .pipeline import run_pipeline
from .splits import make_splits
from .study import stats, thin_mask

OUT = ROOT / "reports" / "study_004"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
EMBARGO = 312
MIN_START = 2 * 288 + 7
HORIZONS = [6, 12, 24]
THRESHOLDS = [1.0, 1.5, 2.0]
SIGNS = [1, -1]
MIN_THINNED = 300
TAKER_RT_BPS, MAKER_RT_BPS = 26.0, 6.0
PART_A = {
    "A1_4h_trend_continuation": {"family": "trend", "param": 48, "threshold": 1.5, "gate": "none", "sign": 1, "H": 12},
    "A2_30m_reversal": {"family": "trend", "param": 6, "threshold": 2.0, "gate": "none", "sign": -1, "H": 6},
}


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def p_one_sided(t):
    return None if t is None or not np.isfinite(t) else 0.5 * (1 - erf(t / sqrt(2)))


def grid() -> list[dict]:
    out = []
    for fam in ("trend", "accel"):
        for L, thr, g, H, sg in itertools.product(LOOKBACKS, THRESHOLDS, GATES, HORIZONS, SIGNS):
            out.append({"family": fam, "param": L, "threshold": thr, "gate": g, "sign": sg, "H": H})
    for N, g, H, sg in itertools.product(BREAKOUT_N, GATES, HORIZONS, SIGNS):
        out.append({"family": "breakout", "param": N, "threshold": 1.0, "gate": g, "sign": sg, "H": H})
    return out


def select(dev_only: pd.DataFrame) -> dict:
    assert not any(c.startswith("val_") for c in dev_only.columns), "selection must not see validation data"
    ok = dev_only[(dev_only["dev_n"] >= MIN_THINNED) & dev_only["dev_t"].notna()]
    if ok.empty:
        raise RuntimeError("no configuration met the minimum sample size")
    best = ok.sort_values(["dev_t", "H"], ascending=[False, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best.items()}


class Evaluator:
    def __init__(self, panel):
        self.panel = panel
        self.f = momentum_features(panel)
        lc = np.log(panel.close)
        self.fwd, self.mkt = {}, {}
        for H in HORIZONS:
            F = np.full(lc.shape, np.nan)
            F[:-H] = lc[H:] - lc[:-H]
            self.fwd[H] = F
            self.mkt[H] = cross_sectional_mean(panel.close, H)
        cfg = dataclasses.replace(load_config().splits, embargo_bars=EMBARGO)
        self.sp = make_splits(len(panel.ts), cfg, MIN_START)

    def evaluate(self, c: dict, ranges: list[tuple[int, int]]) -> tuple[dict, dict]:
        m = signal_mask(self.f, c["family"], c["param"], c["threshold"], c["gate"], c["sign"])
        H = c["H"]
        sel = np.zeros(len(self.panel.ts), bool)
        for a, b in ranges:
            sel[a:b] = True
        m = m & sel[:, None]
        t, a = np.nonzero(m)                       # row-major => sorted by t
        y = self.fwd[H][t, a]
        ok = np.isfinite(y)
        t, a, y = t[ok], a[ok], y[ok]
        ex = y - self.mkt[H][t]
        keep = thin_mask(a, t, H)
        return stats(ex[keep] * 1e4), stats(y[keep] * 1e4)


def search() -> None:
    cfg = load_config(overrides={"data": DATA})
    panel = load_panel(cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    _log(f"panel {len(panel.assets)} x {len(panel.ts)} {panel.kind} fingerprint {panel.fingerprint()}")
    ev = Evaluator(panel)
    dev, val = ev.sp["dev"], ev.sp["val"]
    meta = {"dev": [dev.start, dev.end], "val": [val.start, val.end], "test_sealed": [ev.sp["test"].start, ev.sp["test"].end],
            "embargo_bars": EMBARGO, "dates": {k: [time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.start] / 1000)),
                                                   time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.end - 1] / 1000))]
                                               for k, s in ev.sp.items()}}
    # Part A
    part_a = {}
    for name, c in PART_A.items():
        ex, raw = ev.evaluate(c, [(dev.start, dev.end), (val.start, val.end)])
        part_a[name] = {"config": c, "excess": ex, "raw": raw, "p_one_sided": p_one_sided(ex["t"])}
    ps = sorted(((v["p_one_sided"] if v["p_one_sided"] is not None else 1.0), k) for k, v in part_a.items())
    ok = True
    for i, (p, k) in enumerate(ps):
        part_a[k]["holm_threshold"] = 0.05 / (len(ps) - i)
        ok = ok and p < part_a[k]["holm_threshold"]
        part_a[k]["pass"] = ok
    # Part B
    rows = []
    t0 = time.time()
    for i, c in enumerate(grid()):
        rec = dict(c)
        for nm, s in (("dev", dev), ("val", val)):
            ex, raw = ev.evaluate(c, [(s.start, s.end)])
            rec.update({f"{nm}_n": ex["n"], f"{nm}_t": ex["t"], f"{nm}_mean_bps": ex["mean_bps"], f"{nm}_hit": ex["hit"],
                        f"{nm}_raw_mean_bps": raw["mean_bps"], f"{nm}_raw_t": raw["t"]})
        rows.append(rec)
        if i % 60 == 0:
            _log(f"{i}/360 configs ({time.time() - t0:.0f}s)")
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "part_a.json").write_text(json.dumps(part_a, indent=2, default=float))
    (OUT / "engines.json").write_text(json.dumps(meta, indent=2))
    sel = select(res[[c for c in res.columns if not c.startswith("val_")]])
    (OUT / "selection.json").write_text(json.dumps({
        "selected": sel, "configs_searched": len(res), "rule": "max dev EXCESS t of thinned long signals, n>=300",
        "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, default=float))
    _log("Part A: " + json.dumps({k: (v["excess"]["t"], v["pass"]) for k, v in part_a.items()}))
    _log(f"selected: {sel}")


def validate() -> None:
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    key = ["family", "param", "threshold", "gate", "sign", "H"]
    row = res.loc[(res[key] == pd.Series({k: sel[k] for k in key})).all(axis=1)].iloc[0]
    s1 = bool(pd.notna(row["val_t"]) and row["val_t"] > 1.96)
    s2 = bool(pd.notna(row["val_raw_mean_bps"]) and row["val_raw_mean_bps"] > TAKER_RT_BPS)
    H = int(sel["H"])
    ov = {"data": DATA, "strategy": {"name": "momentum_engine", "hold_bars": H},
          "momentum": {"family": sel["family"], "param": int(sel["param"]), "threshold": float(sel["threshold"]),
                       "gate": sel["gate"], "sign": int(sel["sign"]), "horizon_bars": H}}
    _log("backtest of the selected momentum configuration (test sealed)")
    summ = run_pipeline(cfg_overrides=ov, note="study_004 selected momentum config", progress=lambda f, m: None)
    vm = summ["results"]["val"]["metrics"]
    rnd = summ["results"]["val"]["baselines"].get("random_timing")
    s3 = bool(vm["net_pnl"] > 0 and rnd is not None and vm["net_pnl"] > rnd["p95"])
    out = {
        "selected": sel,
        "validation_signal": {"n": int(row["val_n"]), "mean_bps": row["val_mean_bps"], "t": row["val_t"],
                              "hit": row["val_hit"], "raw_mean_bps": row["val_raw_mean_bps"], "raw_t": row["val_raw_t"],
                              "metric": "excess over cross-sectional market move"},
        "criteria": {"S1_statistical": s1, "S2_economic_taker": s2, "S3_trading": s3},
        "taker_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - TAKER_RT_BPS,
        "maker_upper_bound_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - MAKER_RT_BPS,
        "run_id": summ["run_id"], "selected_val_metrics": vm, "selected_val_random": rnd,
        "selected_dev_metrics": summ["results"]["dev"]["metrics"],
        "val_momentum_quality": summ["results"]["val"].get("momentum_signal_quality"),
        "test_split": "SEALED" if not (s1 and s2 and s3) else "ELIGIBLE FOR ONE CONFIRMATION RUN",
    }
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out["criteria"]))


if __name__ == "__main__":
    {"search": search, "validate": validate}[sys.argv[1] if len(sys.argv) > 1 else "search"]()
