"""Study 013 runner — implements reports/study_013_protocol.md (committed 8244d69) exactly.

    python -m cit.study013 run    # once only, from 2027-03-12 UTC, on dataset forward_2027q1

Per-entry outcomes from prices only (no stops, no portfolio, no halt). D is GUARDIAN's own
high-toxicity flag (`guardian.toxicity_pct_288`, threshold `TOX_VETO_Q`), used unchanged.
Written 2026-12-11, before any of the evaluation data existed. Amendment 1 (same day, before any
statistic on the range): flow fingerprint, DATA-LIMITED label, asset-day power count, week-clustered
robustness, per-asset outcome means.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.guardian import TOX_VETO_Q, toxicity_pct_288
from .study009 import DAY_MS, clustered_ols
from .study011 import holm, p_one_sided

OUT = ROOT / "reports" / "study_013"
DATA = {"dataset": "forward_2027q1", "start_date": "2026-11-08", "end_date": "2027-03-12"}
EVAL_FROM_MS = 1_796_947_200_000          # 2026-12-11 00:00 UTC (decision bars from)
EVAL_TO_MS = 1_804_723_200_000            # 2027-03-11 00:00 UTC (decision bars before)
RUN_NOT_BEFORE_MS = 1_804_809_600_000     # 2027-03-12 00:00 UTC
WARMUP_BARS = 288 + 8640 + 1              # 1-day toxicity + its 30-day percentile window
PRIMARY_H, SECONDARY_H = 48, 12
ECON_FRAC = 0.10                          # beta_D >= 10 % of the D = 0 mean (U1) / rate (U2)
G_BPS = 2.0                               # guardrail: fails only if beta_RET > +2 bp AND p < 0.05
MIN_D_DAYS = 20                           # fewer asset-days with >= MIN_D_BARS_PER_DAY D = 1 bars -> UNDERPOWERED
MIN_D_BARS_PER_DAY = 12                   # Amendment 1: an asset-day counts only with >= 1 hour of D = 1
MAX_D_UNDEFINED = 0.10                    # Amendment 1: > 10 % of evaluation asset-bars without D -> DATA-LIMITED
RV_N = 288                                # trailing realised volatility for the incremental check


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def stop_bps(H: int) -> float:
    return 80.0 * np.sqrt(H / 6.0)


# -- outcomes (evaluation only; never inputs) -------------------------------------------------------
def outcomes(panel, H: int) -> dict[str, np.ndarray]:
    """(T, A) arrays for a long entry decided at the close of t, filled at open[t+1], held to close[t+H].
    NaN where any bar t+1..t+H is missing or beyond the data."""
    o, lo, c = panel.open, panel.low, panel.close
    T, A = o.shape
    mae = np.full((T, A), np.nan)
    ret = np.full((T, A), np.nan)
    if T > H:
        win = np.lib.stride_tricks.sliding_window_view(lo[1:], H, axis=0)          # [t] -> low[t+1 .. t+H]
        n = win.shape[0]                                                             # t = 0 .. T-H-1
        wmin = win.min(axis=-1)                                                      # NaN propagates
        O = o[1:n + 1]
        with np.errstate(invalid="ignore", divide="ignore"):
            mae[:n] = (O - wmin) / O * 1e4
            ret[:n] = (c[H:H + n] - O) / O * 1e4
        cwin = np.lib.stride_tricks.sliding_window_view(c[1:], H, axis=0)            # missing closes too
        bad = ~np.isfinite(cwin).all(axis=-1) | ~np.isfinite(O)
        mae[:n][bad], ret[:n][bad] = np.nan, np.nan
    hit = np.where(np.isfinite(mae), (mae >= stop_bps(H)).astype(float), np.nan)
    return {"MAE": mae, "HIT": hit, "RET": ret}


def trailing_rv(panel, n: int = RV_N) -> np.ndarray:
    """Std of the last n 5-minute log returns ending at t (bars <= t only); NaN until n are available."""
    r = np.vstack([np.full((1, panel.close.shape[1]), np.nan), np.diff(np.log(panel.close), axis=0)])
    return pd.DataFrame(r).rolling(n, min_periods=n).std().to_numpy()


def flag(panel) -> np.ndarray:
    """D(t, a): 1.0 if GUARDIAN's veto would fire, 0.0 if not, NaN if the percentile is unavailable."""
    p = toxicity_pct_288(panel)
    return np.where(np.isfinite(p), (p >= TOX_VETO_Q).astype(float), np.nan)


# -- estimation -------------------------------------------------------------------------------------
def fit(y: np.ndarray, D: np.ndarray, asset: np.ndarray, day: np.ndarray, n_assets: int,
        extra: np.ndarray | None = None) -> dict:
    """y ~ D [+ extra] + asset fixed effects; CR1 standard errors clustered by UTC day."""
    cols = [D] + ([extra] if extra is not None else [])
    fe = (asset[:, None] == np.arange(n_assets)[None, :]).astype(float)
    fe = fe[:, fe.sum(axis=0) > 0]
    X = np.column_stack(cols + [fe])
    beta, se = clustered_ols(y, X, day)
    t = float(beta[0] / se[0]) if se[0] > 0 else None
    return {"beta_D": float(beta[0]), "se": float(se[0]), "t": t, "p_one_sided": p_one_sided(t),
            "ci95": [float(beta[0] - 1.96 * se[0]), float(beta[0] + 1.96 * se[0])], "n": int(len(y)),
            "clusters": int(len(np.unique(day)))}


def guardrail_fails(g: dict) -> bool:
    """G fails only if vetoed entries earn significantly more: beta_RET > +2 bp AND one-sided p < 0.05."""
    return bool(g["beta_D"] > G_BPS and g["p_one_sided"] < 0.05)


def flow_fingerprint(panel) -> str:
    """SHA-256 over the volume inputs of D (Amendment 1); Panel.fingerprint() leaves taker volume out."""
    h = hashlib.sha256()
    for arr in (panel.quote_volume, panel.taker_buy_quote):
        if arr is not None:
            h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()[:16]


def iso_week(day: np.ndarray) -> np.ndarray:
    """Monday-based week index from UTC day numbers (1970-01-01 was a Thursday)."""
    return (day + 3) // 7


def d_undefined(D_all: np.ndarray, lo: int, hi: int, assets: list[str]) -> dict:
    """Per-asset and pooled count/share of evaluation bars where D is undefined (Amendment 1)."""
    seg = ~np.isfinite(D_all[lo:hi])
    n = max(hi - lo, 1)
    per = {a: {"n": int(seg[:, j].sum()), "share": float(seg[:, j].sum() / n)} for j, a in enumerate(assets)}
    share = float(seg.mean()) if seg.size else 1.0
    return {"per_asset": per, "share_pooled": share, "data_limited": share > MAX_D_UNDEFINED}


def episodes(D: np.ndarray) -> int:
    """Runs of consecutive D = 1 along time (NaN breaks nothing; it simply is not 1)."""
    d = np.nan_to_num(D, nan=0.0) == 1
    return int(np.sum(d[1:] & ~d[:-1]) + (1 if len(d) and d[0] else 0))


def analyze(panel, lo: int, hi: int) -> dict:
    """Pure function of a panel and the decision-bar range [lo, hi). Returns the pre-registered tables."""
    A = len(panel.assets)
    D_all = flag(panel)
    rv = trailing_rv(panel)
    undef = d_undefined(D_all, lo, hi, list(panel.assets))
    res: dict = {"horizons": {}, "d_undefined": undef}
    for H in (PRIMARY_H, SECONDARY_H):
        out = outcomes(panel, H)
        t_idx, a_idx = np.meshgrid(np.arange(lo, hi), np.arange(A), indexing="ij")
        t_idx, a_idx = t_idx.ravel(), a_idx.ravel()
        D = D_all[t_idx, a_idx]
        ys = {k: v[t_idx, a_idx] for k, v in out.items()}
        lrv = np.log(rv[t_idx, a_idx])
        ok = np.isfinite(D) & np.isfinite(ys["MAE"]) & np.isfinite(ys["RET"]) & np.isfinite(lrv)
        dropped = int((np.isfinite(D) & ~np.isfinite(ys["MAE"])).sum())
        t_ok, a_ok, D_ok = t_idx[ok], a_idx[ok], D[ok]
        day = panel.ts[t_ok] // DAY_MS
        y = {k: v[ok] for k, v in ys.items()}
        base = {"MAE_mean_D0": float(y["MAE"][D_ok == 0].mean()), "HIT_rate_D0": float(y["HIT"][D_ok == 0].mean()),
                "MAE_mean_D1": float(y["MAE"][D_ok == 1].mean()) if (D_ok == 1).any() else None,
                "HIT_rate_D1": float(y["HIT"][D_ok == 1].mean()) if (D_ok == 1).any() else None,
                "RET_mean_all": float(y["RET"].mean()), "share_D1": float(D_ok.mean())}
        u1 = fit(y["MAE"], D_ok, a_ok, day, A)
        u2 = fit(y["HIT"], D_ok, a_ok, day, A)
        g = fit(y["RET"], D_ok, a_ok, day, A)
        sig = holm({"U1": u1["p_one_sided"], "U2": u2["p_one_sided"]})
        u1["econ_pass"] = u1["beta_D"] >= ECON_FRAC * base["MAE_mean_D0"]
        u2["econ_pass"] = u2["beta_D"] >= ECON_FRAC * base["HIT_rate_D0"]
        u1["pass"] = bool(u1["beta_D"] > 0 and sig["U1"] and u1["econ_pass"])
        u2["pass"] = bool(u2["beta_D"] > 0 and sig["U2"] and u2["econ_pass"])
        g["fails"] = guardrail_fails(g)
        inc = {k: fit(y[k], D_ok, a_ok, day, A, extra=lrv[ok]) for k in ("MAE", "HIT")}
        for k, u in (("MAE", u1), ("HIT", u2)):
            inc[k]["retains_half"] = bool(u["beta_D"] > 0 and inc[k]["beta_D"] >= 0.5 * u["beta_D"])
        week = iso_week(day)
        robust = {}
        for k, u in (("MAE", u1), ("HIT", u2)):
            w = fit(y[k], D_ok, a_ok, week, A)
            robust[k] = {"se": w["se"], "t": w["t"], "p_one_sided": w["p_one_sided"], "clusters": w["clusters"]}
        per_asset = []
        for a, name in enumerate(panel.assets):
            m = a_ok == a
            row = {"asset": name, "n": int(m.sum()), "n_D1": int((D_ok[m] == 1).sum()),
                   "episodes": episodes(D_all[lo:hi, a]),
                   "MAE_mean": float(y["MAE"][m].mean()) if m.any() else None,
                   "HIT_rate": float(y["HIT"][m].mean()) if m.any() else None,
                   "RET_mean": float(y["RET"][m].mean()) if m.any() else None}
            if row["n_D1"] >= 2 and (D_ok[m] == 0).sum() >= 2:
                for k in ("MAE", "HIT"):
                    f = clustered_ols(y[k][m], np.column_stack([np.ones(m.sum()), D_ok[m]]), day[m])
                    row[f"beta_D_{k}"] = float(f[0][1])
            per_asset.append(row)
        log_u1 = fit(np.log1p(y["MAE"]), D_ok, a_ok, day, A)
        d1_days = int(len(np.unique(day[D_ok == 1])))
        ad, cnt = np.unique(np.column_stack([a_ok[D_ok == 1], day[D_ok == 1]]), axis=0, return_counts=True)
        d1_asset_days = int((cnt >= MIN_D_BARS_PER_DAY).sum())
        passed = bool(u1["pass"] and u2["pass"] and not g["fails"])
        res["horizons"][H] = {
            "stop_bps": stop_bps(H), "baseline": base, "U1_MAE": u1, "U2_HIT": u2, "G_RET": g,
            "holm": sig, "incremental_vs_abs_vol": inc, "dropped_missing_label": dropped,
            "descriptive": {"per_asset": per_asset,
                            "assets_beta_MAE_pos": sum(1 for r in per_asset if r.get("beta_D_MAE", 0) > 0),
                            "assets_beta_HIT_pos": sum(1 for r in per_asset if r.get("beta_D_HIT", 0) > 0),
                            "U1_log1p_MAE": log_u1},
            "week_clustered": robust,
            "week_clustered_disagrees": bool(passed and any(r["p_one_sided"] >= 0.05 for r in robust.values())),
            "d1_days": d1_days, "d1_asset_days": d1_asset_days,
            "underpowered": d1_asset_days < MIN_D_DAYS, "data_limited": undef["data_limited"],
            "pass": bool(passed and d1_asset_days >= MIN_D_DAYS and not undef["data_limited"]),
        }
    p, s = res["horizons"][PRIMARY_H], res["horizons"][SECONDARY_H]
    res["verdict"] = {
        "R_eligible_H48": p["pass"], "R_eligible_H12": bool(p["pass"] and s["pass"]),
        "underpowered": p["underpowered"], "data_limited": undef["data_limited"],
        "week_clustered_disagrees": p["week_clustered_disagrees"],
        "risk_info_beyond_abs_vol": bool(p["incremental_vs_abs_vol"]["MAE"]["retains_half"]
                                         and p["incremental_vs_abs_vol"]["HIT"]["retains_half"]),
        "note": "Eligible means the owner MAY switch risk.toxicity_veto on (with live.bootstrap_days >= 32); "
                "nothing is deployed by this study.",
    }
    return res


def eval_range(panel) -> tuple[int, int]:
    lo = int(np.searchsorted(panel.ts, EVAL_FROM_MS))
    hi = int(np.searchsorted(panel.ts, EVAL_TO_MS))
    return lo, hi


def run(now_ms: int | None = None) -> dict:
    now_ms = now_ms or int(time.time() * 1000)
    if now_ms < RUN_NOT_BEFORE_MS:
        raise SystemExit("study 013 may not run before 2027-03-12 00:00 UTC (protocol): its evaluation range "
                         "2026-12-11 -> 2027-03-11 is not complete, and no statistic may be computed on it early")
    if (OUT / "summary.json").exists():
        raise SystemExit("study 013 has already been run; it is run once only")
    panel = load_panel(load_config(overrides={"data": DATA}))
    lo, hi = eval_range(panel)
    assert panel.ts[lo] == EVAL_FROM_MS and lo >= WARMUP_BARS, "warm-up must precede 2026-12-11"
    assert hi + PRIMARY_H < len(panel.ts), "labels for the last decision bars need data after 2027-03-11"
    _log(f"panel {panel.fingerprint()}: decision bars {lo}..{hi - 1}")
    res = analyze(panel, lo, hi)
    res.update({"study": "013", "fingerprint": panel.fingerprint(), "flow_fingerprint": flow_fingerprint(panel),
                "dataset": DATA, "amendment": 1,
                "eval_from": "2026-12-11T00:00Z", "eval_to": "2027-03-11T00:00Z",
                "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, indent=2, default=float))
    _log(json.dumps(res["verdict"], indent=1))
    return res


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
