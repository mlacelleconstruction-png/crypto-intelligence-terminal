"""Study 003 runner — implements reports/study_003_protocol.md exactly.

    python -m cit.study003 search     # Part A (confirmatory) + Part B search; selection on DEV only
    python -m cit.study003 validate   # single validation check + calibrated backtest of the selection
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
from .engines.memory import MemoryEngine
from .evaluation import cross_sectional_mean
from .features import build_features
from .pipeline import LeakageError, run_pipeline, split_embargo
from .splits import make_splits
from .study import score_matrix, select, stats, thin_mask

OUT = ROOT / "reports" / "study_003"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
HORIZONS = [6, 12, 24]
KS = [20, 40, 100]
BANDWIDTHS = [0.5, 1.0, 2.0]
AGREEMENTS = [0.08, 0.12, 0.16]
NOVELTY_Q = [0.8, 0.9, 1.0]
MIN_THINNED = 300
REBUILD = 576
TAKER_RT_BPS, MAKER_RT_BPS = 26.0, 6.0
PART_A = {
    "A1_spec_defaults": {"k": 40, "bandwidth": 1.0, "novelty_threshold": 1.40, "agreement": 0.12},
    "A2_study002_selection": {"k": 100, "bandwidth": 1.0, "novelty_threshold": 1.608332528607463, "agreement": 0.12},
}


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def p_one_sided(t: float | None) -> float | None:
    if t is None or not np.isfinite(t):
        return None
    return 0.5 * (1 - erf(t / sqrt(2)))          # normal approximation (n is in the thousands)


def base_config():
    return load_config(overrides={"data": DATA, "memory": {"rebuild_every_bars": REBUILD}})


def _evaluate(rows_mask, a_q, t_q, vals, H):
    sel = np.nonzero(rows_mask)[0]
    keep = sel[thin_mask(a_q[sel], t_q[sel], H)]
    return stats(vals[keep] * 1e4)


def search() -> None:
    cfg0 = base_config()
    panel = load_panel(cfg0)
    OUT.mkdir(parents=True, exist_ok=True)
    _log(f"panel: {len(panel.assets)} assets x {len(panel.ts)} bars, {panel.kind}, fingerprint {panel.fingerprint()}")
    rows, part_a, meta = [], {}, []
    for H in HORIZONS:
        mcfg = dataclasses.replace(cfg0.memory, horizon_bars=H, embargo_bars=max(6, H), feature_set="returns6", k=max(KS))
        cfg = dataclasses.replace(cfg0, memory=mcfg)
        fs = build_features(panel, mcfg)
        sp = make_splits(len(panel.ts), dataclasses.replace(cfg.splits, embargo_bars=split_embargo(cfg)),
                         mcfg.vol_window + mcfg.returns_per_vector + 1)
        dev, val = sp["dev"], sp["val"]
        q = np.nonzero(((fs.t >= dev.start) & (fs.t < dev.end)) | ((fs.t >= val.start) & (fs.t < val.end)))[0]
        _log(f"H{H}: searching {len(q)} queries (bank up to {len(fs)})")
        t0 = time.time()
        eng = MemoryEngine(fs, mcfg)
        df, M = eng.neighbour_matrix(q, progress=None)
        secs = time.time() - t0
        M = M.astype(np.int32)                       # memory: ~1M queries x 100 neighbours
        valid = M >= 0
        t_q = df["t"].to_numpy(); a_q = df["asset"].to_numpy(); qi = df["fs_index"].to_numpy()
        D = np.empty(M.shape, dtype=np.float32)
        Y = np.empty(M.shape, dtype=np.float32)
        for a in range(0, len(qi), 20000):
            sl = slice(a, a + 20000)
            Mi, v = np.where(valid[sl], M[sl], 0), valid[sl]
            if (np.where(v, eng.eligible_from[Mi], -1) > t_q[sl, None]).any():
                raise LeakageError(f"H{H}: neighbour label not yet known")
            D[sl] = np.where(v, np.linalg.norm(fs.X[Mi] - fs.X[qi[sl]][:, None, :], axis=2), np.nan)
            Y[sl] = np.where(v, fs.y[Mi], np.nan)
        del M, eng
        y_q = fs.y[qi]
        mkt = cross_sectional_mean(panel.close, H)[t_q]
        ex_q = y_q - mkt
        known = np.isfinite(ex_q)
        in_dev = (t_q >= dev.start) & (t_q < dev.end)
        in_val = (t_q >= val.start) & (t_q < val.end)
        meta.append({"H": H, "leakage_violations": 0, "queries": int(len(df)), "seconds": round(secs, 1), "dev": [dev.start, dev.end],
                     "val": [val.start, val.end], "test_sealed": [sp["test"].start, sp["test"].end]})
        _log(f"H{H}: search {secs:.0f}s")

        if H == 6:                                   # Part A: pre-specified configs, dev + val combined
            for name, c in PART_A.items():
                score, mean_d = score_matrix(D, Y, valid, c["k"], c["bandwidth"])
                lm = (mean_d <= c["novelty_threshold"]) & (score >= c["agreement"]) & known
                both = in_dev | in_val
                s_ex = _evaluate(lm & both, a_q, t_q, ex_q, H)
                s_raw = _evaluate(lm & both, a_q, t_q, y_q, H)
                sm = (mean_d <= c["novelty_threshold"]) & (score <= -c["agreement"]) & known
                s_short = _evaluate(sm & both, a_q, t_q, ex_q, H)
                part_a[name] = {"config": c, "excess": s_ex, "raw": s_raw, "short_excess_diagnostic": s_short,
                                "p_one_sided": p_one_sided(s_ex["t"])}
        for k, h in itertools.product(KS, BANDWIDTHS):
            score, mean_d = score_matrix(D, Y, valid, k, h)
            for qn in NOVELTY_Q:
                thr = float(np.quantile(mean_d[in_dev], qn)) if qn < 1 else float("inf")
                for agr in AGREEMENTS:
                    lm = (mean_d <= thr) & (score >= agr) & known
                    rec = {"H": H, "feature_set": "returns6", "k": k, "bandwidth": h, "novelty_q": qn,
                           "novelty_threshold": thr, "agreement": agr}
                    for nm, msk in (("dev", in_dev), ("val", in_val)):
                        se = _evaluate(lm & msk, a_q, t_q, ex_q, H)
                        sr = _evaluate(lm & msk, a_q, t_q, y_q, H)
                        rec.update({f"{nm}_n": se["n"], f"{nm}_t": se["t"], f"{nm}_mean_bps": se["mean_bps"],
                                    f"{nm}_hit": se["hit"], f"{nm}_raw_mean_bps": sr["mean_bps"], f"{nm}_raw_t": sr["t"]})
                    rows.append(rec)
        del D, Y
    # Holm over the two Part A tests
    ps = sorted(((v["p_one_sided"] if v["p_one_sided"] is not None else 1.0, k) for k, v in part_a.items()))
    m, holm_pass = len(ps), True
    for i, (p, k) in enumerate(ps):
        thr = 0.05 / (m - i)
        part_a[k]["holm_threshold"] = thr
        holm_pass = holm_pass and p < thr
        part_a[k]["pass"] = holm_pass
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "part_a.json").write_text(json.dumps(part_a, indent=2, default=float))
    (OUT / "engines.json").write_text(json.dumps(meta, indent=2))
    dev_only = res[[c for c in res.columns if not c.startswith("val_")]]
    dev_only = dev_only[dev_only["dev_n"] >= MIN_THINNED]
    sel = select(dev_only)
    (OUT / "selection.json").write_text(json.dumps({
        "selected": sel, "configs_searched": len(res), "rule": "max dev EXCESS t-stat of thinned long MATCH, n>=300",
        "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, default=float))
    _log(f"Part A: {json.dumps({k: (v['excess']['t'], v['pass']) for k, v in part_a.items()})}")
    _log(f"selected: {sel}")


def validate() -> None:
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    key = ["H", "k", "bandwidth", "novelty_q", "agreement"]
    row = res.loc[(res[key] == pd.Series({k: sel[k] for k in key})).all(axis=1)].iloc[0]
    s1 = bool(pd.notna(row["val_t"]) and row["val_t"] > 1.96)
    s2 = bool(pd.notna(row["val_raw_mean_bps"]) and row["val_raw_mean_bps"] > TAKER_RT_BPS)
    H = int(sel["H"])
    ov = {"data": DATA, "memory": {"rebuild_every_bars": REBUILD, "horizon_bars": H, "embargo_bars": max(6, H),
                                   "k": int(sel["k"]), "bandwidth": float(sel["bandwidth"]),
                                   "agreement_threshold": float(sel["agreement"]),
                                   "novelty_threshold": float(sel["novelty_threshold"]) if np.isfinite(sel["novelty_threshold"]) else 1e9,
                                   "calibration": "walk_forward"},
          "strategy": {"hold_bars": H}}
    _log("calibrated backtest of the selected configuration on the 2-year dataset (test sealed)")
    summ = run_pipeline(cfg_overrides=ov, note="study_003 selected config (calibrated)",
                        progress=lambda f, m: None)
    vm = summ["results"]["val"]["metrics"]
    rnd = summ["results"]["val"]["baselines"].get("random_timing")
    s3 = bool(vm["net_pnl"] > 0 and rnd is not None and vm["net_pnl"] > rnd["p95"])
    vq = summ["results"]["val"]["signal_quality"]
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
        "selected_calibration": vq.get("calibration_brier"), "val_signal_quality": vq,
        "test_split": "SEALED" if not (s1 and s2 and s3) else "ELIGIBLE FOR ONE CONFIRMATION RUN",
    }
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out["criteria"]))


if __name__ == "__main__":
    {"search": search, "validate": validate}[sys.argv[1] if len(sys.argv) > 1 else "search"]()
