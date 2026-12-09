"""Study 002 runner — implements reports/study_002_protocol.md exactly.

    python -m cit.study search      # 8 neighbour searches + 648 re-scored configs, selection on DEV only
    python -m cit.study validate    # single validation check + calibrated backtest of the selected config

Selection code only ever sees development-split columns. Validation columns are computed for the
transparency table but are not passed to `select()`.
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.memory import MemoryEngine
from .features import build_features
from .pipeline import LeakageError, run_pipeline, split_embargo
from .splits import make_splits

OUT = ROOT / "reports" / "study_002"
HORIZONS = [6, 12, 24, 48]
FEATURE_SETS = ["returns6", "returns6+context"]
KS = [20, 40, 100]
BANDWIDTHS = [0.5, 1.0, 2.0]
AGREEMENTS = [0.08, 0.12, 0.16]
NOVELTY_Q = [0.8, 0.9, 1.0]
MIN_THINNED = 200
TAKER_RT_BPS = 26.0
MAKER_RT_BPS = 6.0


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def thin_mask(asset: np.ndarray, t: np.ndarray, horizon: int) -> np.ndarray:
    """Greedy chronological thinning: at most one row per asset per `horizon` bars (rows sorted by t)."""
    keep = np.zeros(len(t), bool)
    last: dict[int, int] = {}
    for i, (a, tt) in enumerate(zip(asset, t)):
        if tt - last.get(a, -10 ** 9) >= horizon:
            keep[i] = True
            last[a] = tt
    return keep


def stats(r_bps: np.ndarray) -> dict:
    n = len(r_bps)
    if n < 2:
        return {"n": n, "mean_bps": None, "t": None, "hit": None}
    sd = r_bps.std(ddof=1)
    return {"n": n, "mean_bps": float(r_bps.mean()), "t": float(r_bps.mean() / (sd / np.sqrt(n))) if sd > 0 else None,
            "hit": float((r_bps > 0).mean())}


def score_matrix(D, Y, valid, k, h):
    Dk, Yk, Vk = D[:, :k], Y[:, :k], valid[:, :k]
    d0 = np.where(Vk[:, :1], Dk[:, :1], 0.0)
    w = np.where(Vk, np.exp(-(np.nan_to_num(Dk) ** 2 - d0 ** 2) / h ** 2), 0.0)
    sw = w.sum(1)
    sw = np.where(sw > 0, sw, np.nan)
    p_up = (w * (Yk > 0)).sum(1) / sw
    p_dn = (w * (Yk < 0)).sum(1) / sw
    mean_d = np.nanmean(np.where(Vk, Dk, np.nan), axis=1)
    return 0.5 * (p_up - p_dn), mean_d


def search() -> pd.DataFrame:
    cfg0 = load_config()
    panel = load_panel(cfg0)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    engine_meta = []
    for H, fset in itertools.product(HORIZONS, FEATURE_SETS):
        tag = f"H{H}_{'ctx' if 'context' in fset else 'ret'}"
        mcfg = dataclasses.replace(cfg0.memory, horizon_bars=H, embargo_bars=max(6, H), feature_set=fset, k=max(KS))
        cfg = dataclasses.replace(cfg0, memory=mcfg)
        fs = build_features(panel, mcfg)
        min_start = (7 * mcfg.vol_window + 1) if "context" in fset else mcfg.vol_window + mcfg.returns_per_vector + 1
        sp = make_splits(len(panel.ts), dataclasses.replace(cfg.splits, embargo_bars=split_embargo(cfg)), min_start)
        dev, val = sp["dev"], sp["val"]
        q = np.nonzero(((fs.t >= dev.start) & (fs.t < dev.end)) | ((fs.t >= val.start) & (fs.t < val.end)))[0]
        t0 = time.time()
        eng = MemoryEngine(fs, mcfg)
        df, M = eng.neighbour_matrix(q)
        secs = time.time() - t0
        valid = M >= 0
        Mi = np.where(valid, M, 0)
        if (np.where(valid, eng.eligible_from[Mi], -1) > df["t"].to_numpy()[:, None]).any():
            raise LeakageError(f"{tag}: neighbour label not yet known")
        qi = df["fs_index"].to_numpy()
        D = np.empty(M.shape)
        for a in range(0, len(qi), 5000):                       # chunked to bound memory
            sl = slice(a, a + 5000)
            D[sl] = np.linalg.norm(fs.X[Mi[sl]] - fs.X[qi[sl]][:, None, :], axis=2)
        D[~valid] = np.nan
        Y = np.where(valid, fs.y[Mi], np.nan)
        y_q = fs.y[qi]
        t_q, a_q = df["t"].to_numpy(), df["asset"].to_numpy()
        in_dev = (t_q >= dev.start) & (t_q < dev.end)
        in_val = (t_q >= val.start) & (t_q < val.end)
        known = np.isfinite(y_q)
        engine_meta.append({"tag": tag, "H": H, "feature_set": fset, "queries": int(len(df)), "seconds": round(secs, 1),
                            "dims": int(fs.X.shape[1]), "dev": [dev.start, dev.end], "val": [val.start, val.end]})
        _log(f"{tag}: {len(df)} queries, {fs.X.shape[1]}-D, search {secs:.0f}s")
        for k, h in itertools.product(KS, BANDWIDTHS):
            score, mean_d = score_matrix(D, Y, valid, k, h)
            for qn in NOVELTY_Q:
                thr = float(np.quantile(mean_d[in_dev], qn)) if qn < 1 else float("inf")   # fitted on DEV only
                for agr in AGREEMENTS:
                    long_match = (mean_d <= thr) & (score >= agr) & known
                    rec = {"H": H, "feature_set": fset, "k": k, "bandwidth": h, "novelty_q": qn,
                           "novelty_threshold": thr, "agreement": agr}
                    for name, msk in (("dev", in_dev), ("val", in_val)):
                        sel = np.nonzero(long_match & msk)[0]
                        keep = sel[thin_mask(a_q[sel], t_q[sel], H)]
                        s = stats(y_q[keep] * 1e4)
                        rec.update({f"{name}_n": s["n"], f"{name}_mean_bps": s["mean_bps"], f"{name}_t": s["t"],
                                    f"{name}_hit": s["hit"], f"{name}_signals_unthinned": int(len(sel))})
                    rows.append(rec)
        del D, Y, M
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "engines.json").write_text(json.dumps(engine_meta, indent=2))
    sel = select(res[[c for c in res.columns if not c.startswith("val_")]])
    (OUT / "selection.json").write_text(json.dumps({"selected": sel, "configs_searched": len(res),
                                                   "rule": "max dev t-stat of thinned long MATCH returns, n>=200",
                                                   "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                                                  indent=2, default=float))
    _log(f"selected: {sel}")
    return res


def select(dev_only: pd.DataFrame) -> dict:
    assert not any(c.startswith("val_") for c in dev_only.columns), "selection must not see validation data"
    ok = dev_only[(dev_only["dev_n"] >= MIN_THINNED) & dev_only["dev_t"].notna()]
    if ok.empty:
        raise RuntimeError("no configuration met the minimum sample size")
    best = ok.sort_values(["dev_t", "k", "H"], ascending=[False, True, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best.items()}


def validate() -> dict:
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    match = res[(res["H"] == sel["H"]) & (res["feature_set"] == sel["feature_set"]) & (res["k"] == sel["k"])
                & (res["bandwidth"] == sel["bandwidth"]) & (res["novelty_q"] == sel["novelty_q"])
                & (res["agreement"] == sel["agreement"])].iloc[0]
    s1 = bool(match["val_t"] is not None and np.isfinite(match["val_t"]) and match["val_mean_bps"] > 0 and match["val_t"] > 1.96)
    s2 = bool(match["val_mean_bps"] is not None and match["val_mean_bps"] > TAKER_RT_BPS)
    H = int(sel["H"])
    overrides = {
        "memory": {"horizon_bars": H, "embargo_bars": max(6, H), "feature_set": sel["feature_set"], "k": int(sel["k"]),
                   "bandwidth": float(sel["bandwidth"]), "agreement_threshold": float(sel["agreement"]),
                   "novelty_threshold": float(sel["novelty_threshold"]) if np.isfinite(sel["novelty_threshold"]) else 1e9,
                   "calibration": "walk_forward"},
        "strategy": {"hold_bars": H},
    }
    _log("running calibrated validation backtest of the selected configuration")
    summ = run_pipeline(cfg_overrides=overrides, note="study_002 selected config (calibrated)")
    vm = summ["results"]["val"]["metrics"]
    rnd = summ["results"]["val"]["baselines"].get("random_timing")
    s3 = bool(vm["net_pnl"] > 0 and rnd is not None and vm["net_pnl"] > rnd["p95"])
    # baseline config with calibration only (spec defaults), for the calibration comparison
    _log("running spec-default config with walk-forward calibration for comparison")
    base = run_pipeline(cfg_overrides={"memory": {"calibration": "walk_forward"}},
                        note="study_002 spec defaults + calibration")
    out = {
        "selected": sel,
        "validation_signal": {"n": int(match["val_n"]), "mean_bps": match["val_mean_bps"], "t": match["val_t"],
                              "hit": match["val_hit"]},
        "criteria": {"S1_statistical": s1, "S2_economic_taker": s2, "S3_trading": s3},
        "maker_upper_bound_net_bps": None if match["val_mean_bps"] is None else match["val_mean_bps"] - MAKER_RT_BPS,
        "taker_net_bps": None if match["val_mean_bps"] is None else match["val_mean_bps"] - TAKER_RT_BPS,
        "selected_run_id": summ["run_id"], "selected_val_metrics": vm, "selected_val_random": rnd,
        "selected_calibration": summ["results"]["val"]["signal_quality"].get("calibration_brier"),
        "baseline_calibrated_run_id": base["run_id"],
        "baseline_calibration": base["results"]["val"]["signal_quality"].get("calibration_brier"),
        "baseline_calibrated_val_metrics": base["results"]["val"]["metrics"],
        "test_split": "SEALED" if not (s1 and s2 and s3) else "ELIGIBLE FOR ONE CONFIRMATION RUN",
    }
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out["criteria"]))
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "search"
    {"search": search, "validate": validate}[cmd]()
