"""Signal-quality research statistics for MEMORY (separate from trading P&L).

Realized labels are joined here, AFTER all signals were produced, and are never fed back into
signal generation. Overlap: consecutive 30-minute labels of one asset share returns, so raw hit
counts overstate independent evidence. We therefore also report a thinned sample with at most one
signal per asset per horizon window and a z-score computed on that thinned count.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _thin(df: pd.DataFrame, horizon: int) -> pd.DataFrame:
    keep, last = [], {}
    for idx, a, t in zip(df.index, df["asset"], df["t"]):
        if t - last.get(a, -10 ** 9) >= horizon:
            keep.append(idx); last[a] = t
    return df.loc[keep]


def forward_return_matrix(close: np.ndarray, horizon: int) -> np.ndarray:
    """(T, A) realised forward log returns ln(C[t+H]/C[t]); NaN where unknown. Evaluation only."""
    lc = np.log(close)
    out = np.full(lc.shape, np.nan)
    out[:-horizon] = lc[horizon:] - lc[:-horizon]
    return out


def cross_sectional_mean(close: np.ndarray, horizon: int) -> np.ndarray:
    """(T,) mean forward return across assets with a known label — the market's own move."""
    F = forward_return_matrix(close, horizon)
    with np.errstate(all="ignore"):
        cnt = np.isfinite(F).sum(1)
        return np.where(cnt > 0, np.nansum(F, 1) / np.maximum(cnt, 1), np.nan)


def thinned_long_stats(match_rows: pd.DataFrame, horizon: int, col: str = "y", direction: int = 1) -> dict | None:
    """Pre-registered study statistic: MATCH signals of one direction, at most one per asset per
    horizon, realised `col` (raw `y` or cross-sectional `excess`) mean / sd / t-statistic in bp."""
    longs = match_rows[match_rows["direction"] == direction].sort_values("t")
    longs = longs[np.isfinite(longs[col])]
    if not len(longs):
        return None
    th = _thin(longs, horizon)
    r = th[col].to_numpy() * 1e4
    n = len(r)
    sd = float(r.std(ddof=1)) if n > 1 else float("nan")
    t = float(r.mean() / (sd / np.sqrt(n))) if n > 1 and sd > 0 else float("nan")
    return {"n": n, "mean_bps": round(float(r.mean()), 4), "sd_bps": round(sd, 4),
            "t_stat": round(t, 4) if np.isfinite(t) else None, "hit_rate_pct": round(float((r > 0).mean() * 100), 3)}


def signal_quality(mem: pd.DataFrame, y_realized: np.ndarray, horizon: int,
                   market_move: np.ndarray | None = None) -> dict:
    """`market_move` (aligned with rows) = cross-sectional mean forward return at each row's bar;
    when given, excess-over-drift statistics are added."""
    if len(mem) == 0:
        return {"evaluated": 0}
    df = mem.copy()
    df["y"] = y_realized
    if market_move is not None:
        df["excess"] = y_realized - market_move
    df = df[np.isfinite(df["y"])]
    out: dict = {"evaluated": int(len(df)), "class_counts": df["cls"].value_counts().to_dict(),
                 "base_rate_up_pct": round(float((df["y"] > 0).mean() * 100), 3),
                 "mean_forward_return_bps": round(float(df["y"].mean() * 1e4), 3)}
    rho = df[["exp_ret", "y"]].rank().corr().iloc[0, 1] if len(df) > 2 else np.nan
    out["spearman_expected_vs_realized"] = None if not np.isfinite(rho) else round(float(rho), 5)
    m = df[df["cls"] == "MATCH"]
    if len(m):
        hit = (np.sign(m["y"]) == m["direction"]).mean()
        thin = _thin(m.sort_values("t"), horizon)
        hit_thin = (np.sign(thin["y"]) == thin["direction"]).mean() if len(thin) else np.nan
        z = (hit_thin - 0.5) * 2 * np.sqrt(len(thin)) if len(thin) else np.nan
        out["match"] = {
            "count": int(len(m)), "longs": int((m["direction"] == 1).sum()), "shorts": int((m["direction"] == -1).sum()),
            "directional_hit_rate_pct": round(float(hit * 100), 3),
            "mean_directional_return_bps": round(float((m["y"] * m["direction"]).mean() * 1e4), 3),
            "mean_predicted_edge_bps": round(float((m["exp_ret"] * m["direction"]).mean() * 1e4), 3),
            "thinned_count": int(len(thin)),
            "thinned_hit_rate_pct": round(float(hit_thin * 100), 3) if np.isfinite(hit_thin) else None,
            "thinned_z_vs_coinflip": round(float(z), 3) if np.isfinite(z) else None,
            "mean_n_eff": round(float(m["n_eff"].mean()), 2),
            "mean_n_eff_cluster": round(float(m["n_eff_cluster"].mean()), 2),
        }
        lt = thinned_long_stats(m, horizon)
        if lt:
            out["long_match_thinned"] = lt
        if "excess" in m:
            for key, d in (("long_match_thinned_excess", 1), ("short_match_thinned_excess_diagnostic", -1)):
                st = thinned_long_stats(m, horizon, "excess", d)
                if st:
                    out[key] = st
    if "p_up_cal" in df:
        ok = np.isfinite(df["p_up_cal"])
        out["calibration_brier"] = {
            "rows": int(ok.sum()),
            "raw": round(float(np.mean((df.loc[ok, "p_up"] - (df.loc[ok, "y"] > 0)) ** 2)), 6) if ok.any() else None,
            "calibrated": round(float(np.mean((df.loc[ok, "p_up_cal"] - (df.loc[ok, "y"] > 0)) ** 2)), 6) if ok.any() else None,
            # reference: constant forecast equal to this period's own up-rate (in-sample, optimistic)
            "constant_base_rate": round(float(np.var((df.loc[ok, "y"] > 0).astype(float))), 6) if ok.any() else None,
        }
    out["mean_distance"] = round(float(df["mean_dist"].mean()), 4)
    # calibration by predicted p_up decile
    try:
        df["bin"] = pd.qcut(df["p_up"], 5, duplicates="drop")
        cal = df.groupby("bin", observed=True).agg(p_up=("p_up", "mean"), realized_up=("y", lambda s: (s > 0).mean()),
                                                   n=("y", "size"))
        out["calibration"] = [{"p_up_mean": round(float(r.p_up), 4), "realized_up": round(float(r.realized_up), 4),
                               "n": int(r.n)} for r in cal.itertuples()]
    except ValueError:
        out["calibration"] = []
    return out
