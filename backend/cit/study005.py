"""Study 005 — LIQUIDITY: measured execution costs vs the backtest's assumption.

Protocol: reports/study_005_protocol.md (committed before any collector-v2 data existed).

    python -m cit.study005 status      # window progress + data-quality checks (no cost statistics)
    python -m cit.study005 analyze     # confirmatory analysis; refuses until the window is complete

Every rule below (window, thresholds, verdicts, adopted cost) is fixed by the protocol.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT, Config, load_config
from .live import recorder

OUT = ROOT / "reports" / "study_005"
DAY_MS = 86_400_000
MIN_DAYS = 14                  # calendar days after the first collector-v2 snapshot
MAX_DAYS = 28                  # analyse anyway at this point, labelled UNDERPOWERED
MIN_SNAPSHOTS = 10_080         # per asset (= 7 days at one per minute)
ASSUMED_COST_BPS = 3.0         # half_spread 1 + slippage 2, per side, at protocol time
SIZES = ("1k", "10k", "100k")
RX_GATE = 1.5                  # volatility-expansion level from study 004
MATERIAL_RATIO = 1.5
MIN_HIGH_VOL = 200
BOOT_N, BOOT_SEED = 1000, 5    # Amendment 1: exploratory day-block bootstrap
COST_COLS = [f"cost_{sd}_{s}_bps" for sd in ("buy", "sell") for s in SIZES]
DISCLOSURE = ("Live measured costs were visible on the dashboard during the window (operational "
              "monitoring, allowed by the protocol; every rule was fixed in advance).")


# -- data -----------------------------------------------------------------------------------------
def load_v2(cfg: Config) -> pd.DataFrame:
    df = recorder.load(cfg, "orderbook")
    if df.empty or "collector" not in df:
        return pd.DataFrame()
    return df[df["collector"].fillna(1).astype(int) >= 2].reset_index(drop=True)


def window(df: pd.DataFrame, now_ms: int) -> dict:
    """Mechanical window rule. End = first UTC midnight >= start + 14 d at which every asset has
    >= 10,080 snapshots before it; at start + 28 d (midnight) the window closes regardless."""
    if df.empty:
        return {"start_ts": None, "complete": False, "reason": "no collector-v2 snapshots yet"}
    start = int(df["ts"].min())
    min_end = -(-(start + MIN_DAYS * DAY_MS) // DAY_MS) * DAY_MS     # first UTC midnight >= start + 14 d
    max_end = min_end + (MAX_DAYS - MIN_DAYS) * DAY_MS
    end, underpowered = None, False
    m = min_end
    while m <= min(max_end, (now_ms // DAY_MS) * DAY_MS):
        counts = df[df["ts"] < m].groupby("asset").size()
        if len(counts) and counts.min() >= MIN_SNAPSHOTS:
            end = m
            break
        if m == max_end:
            end, underpowered = m, True
        m += DAY_MS
    counts_now = df[df["ts"] < (end or now_ms)].groupby("asset").size().to_dict()
    return {"start_ts": start, "earliest_end_ts": min_end, "latest_end_ts": max_end, "end_ts": end,
            "complete": end is not None, "underpowered": underpowered,
            "snapshots_per_asset": {k: int(v) for k, v in counts_now.items()},
            "days_elapsed": round((now_ms - start) / DAY_MS, 2)}


def quantile(x: np.ndarray, q: float) -> float:
    """Empirical quantile without interpolation (an observed value; safe with +inf = censored)."""
    return float(np.quantile(x, q, method="inverted_cdf"))


def side_costs(g: pd.DataFrame, size: str) -> np.ndarray:
    """Buy and sell costs pooled; a book too thin to fill the order counts as +inf (censored)."""
    c = pd.concat([g[f"cost_buy_{size}_bps"], g[f"cost_sell_{size}_bps"]]).astype(float)
    return c.fillna(np.inf).to_numpy()


def verdict(costs: np.ndarray, assumed: float = ASSUMED_COST_BPS) -> str:
    med, p90 = quantile(costs, 0.5), quantile(costs, 0.9)
    if p90 <= assumed:
        return "ADEQUATE"
    if med <= assumed:
        return "BORDERLINE"
    return "OPTIMISTIC"


def snapshot_rx(snap_ts: np.ndarray, bar_ts: np.ndarray, rx: np.ndarray, step_ms: int) -> np.ndarray:
    """rx of the last bar COMPLETED before each snapshot (bar open + step <= snapshot time)."""
    t = np.searchsorted(bar_ts, snap_ts - step_ms, side="right") - 1
    out = np.full(len(snap_ts), np.nan)
    ok = t >= 0
    out[ok] = rx[t[ok]]
    return out


def _q(x: np.ndarray, q: float) -> float | None:
    v = quantile(x, q) if len(x) else np.nan
    return round(v, 4) if np.isfinite(v) else None


def save_once(out: Path, res: dict, default=None) -> None:
    """Amendment 2: results.json appears whole or not at all, and never replaces an existing one."""
    out.mkdir(parents=True, exist_ok=True)
    tmp, target = out / f"results.{os.getpid()}.tmp", out / "results.json"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(res, indent=2, default=default))
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(5):
            if target.exists():
                raise SystemExit(f"{target.parent.name} already has results; it is run once only")
            try:
                os.rename(tmp, target)                 # on Windows this refuses to overwrite
                return
            except PermissionError:                    # e.g. a virus scanner holds the new file
                time.sleep(1)
            except FileExistsError:
                continue
        raise RuntimeError("results could not be saved")
    finally:
        tmp.unlink(missing_ok=True)


def fingerprint(df: pd.DataFrame, cols: list[str]) -> str:
    """SHA-256 of the given columns, rows sorted by (asset, ts): identical input -> identical hash."""
    d = df.sort_values([c for c in ("asset", "ts") if c in df]).reset_index(drop=True)
    return hashlib.sha256(d[cols].to_csv(index=False, float_format="%.10g").encode()).hexdigest()


def day_block_ci(costs_by_day: list[np.ndarray], q: float, n: int = BOOT_N, seed: int = BOOT_SEED,
                 level: float = 0.90) -> list[float | None] | None:
    """Exploratory: resample whole UTC days with replacement; interval of the pooled quantile."""
    if len(costs_by_day) < 2:
        return None
    rng = np.random.default_rng(seed)
    k = len(costs_by_day)
    est = np.array([quantile(np.concatenate([costs_by_day[i] for i in rng.integers(0, k, k)]), q)
                    for _ in range(n)])
    lo, hi = np.quantile(est, [(1 - level) / 2, (1 + level) / 2], method="inverted_cdf")
    return [round(float(v), 4) if np.isfinite(v) else None for v in (lo, hi)]


# -- analysis -------------------------------------------------------------------------------------
def analyze_frame(df: pd.DataFrame, rx_by_asset: dict[str, np.ndarray] | None) -> dict:
    """Pure function of the window's snapshots (+ rx per snapshot). Returns the pre-registered tables."""
    primary, h2, explore = [], [], []
    for asset, g in df.groupby("asset"):
        c = side_costs(g, "1k")
        p75 = quantile(c, 0.75)
        row = {"asset": asset, "snapshots": int(len(g)), "n_costs": int(len(c)),
               "censored_frac": round(float(np.isinf(c).mean()), 5),
               "median_bps": _q(c, 0.5), "p75_bps": _q(c, 0.75), "p90_bps": _q(c, 0.9),
               "assumed_bps": ASSUMED_COST_BPS, "verdict": verdict(c)}
        adopted = max(ASSUMED_COST_BPS, p75)
        days = (g["ts"].to_numpy() // DAY_MS)
        by_day = [side_costs(g[days == d], "1k") for d in np.unique(days)]
        row["exploratory_day_block_ci90"] = {"median_bps": day_block_ci(by_day, 0.5),
                                             "p90_bps": day_block_ci(by_day, 0.9), "days": len(by_day)}
        if rx_by_asset is not None:
            r1 = np.asarray(rx_by_asset[asset], dtype=float)
            rx = np.concatenate([r1, r1])                            # side_costs = [buys..., sells...]
            hi, lo = c[rx >= RX_GATE], c[(rx < RX_GATE) & np.isfinite(rx)]
            ratio = (quantile(hi, 0.5) / quantile(lo, 0.5)) if len(hi) and len(lo) and quantile(lo, 0.5) > 0 else None
            # an infinite ratio (the high-vol median order cannot be filled) is material; Amendment 2
            material = ratio is not None and ratio > MATERIAL_RATIO and len(hi) >= MIN_HIGH_VOL * 2
            before = adopted
            if material:
                adopted = max(adopted, quantile(hi, 0.75))
            mh, ml = _q(hi, 0.5), _q(lo, 0.5)
            hv_days = np.unique(np.concatenate([days, days])[rx >= RX_GATE]) if len(hi) else []
            h2.append({"asset": asset, "n_high_vol": int(len(hi) // 2), "n_normal": int(len(lo) // 2),
                       "median_high_vol_bps": mh, "median_normal_bps": ml,
                       "diff_bps": round(mh - ml, 4) if mh is not None and ml is not None else None,
                       "high_vol_days": int(len(hv_days)),
                       "high_vol_median_censored": bool(len(hi) and np.isinf(quantile(hi, 0.5))),
                       "ratio": round(ratio, 4) if ratio is not None and np.isfinite(ratio) else None,
                       "material": bool(material), "decision_relevant": bool(material and adopted > before)})
        row["adopted_cost_bps"] = round(adopted, 4) if np.isfinite(adopted) else None
        primary.append(row)
        ex = {"asset": asset, "spread_bps_median": round(float(g["spread_bps"].median()), 4)}
        for s in SIZES[1:]:
            cs = side_costs(g, s)
            ex[f"median_{s}_bps"], ex[f"p90_{s}_bps"] = _q(cs, 0.5), _q(cs, 0.9)
            ex[f"censored_{s}_frac"] = round(float(np.isinf(cs).mean()), 5)
        for x in (5, 10, 25):
            d = (g[f"bid_depth_{x}bp"].astype(float) + g[f"ask_depth_{x}bp"].astype(float)).dropna()
            ex[f"depth_{x}bp_usd_median"] = round(float(d.median()), 2) if len(d) else None
        hours = pd.to_datetime(g["ts"], unit="ms").dt.hour.to_numpy()
        ex["median_1k_by_hour_utc"] = {int(h): _q(side_costs(g[hours == h], "1k"), 0.5) for h in range(24)
                                       if (hours == h).any()}
        explore.append(ex)
    return {"primary": primary, "h2_volatility": h2, "exploratory": explore}


def require_candles(panel_ts: np.ndarray, lo: int, last_snapshot: int, step: int) -> None:
    """Amendment 2: refuse a candle download that was cut short. Otherwise the last known rx would
    silently stand in for every later snapshot (and the shortest coin shortens all of them)."""
    need = last_snapshot // step * step - step            # the last bar completed before that snapshot
    if not len(panel_ts) or panel_ts[0] > lo + step or panel_ts[-1] < need:
        raise RuntimeError("candles incomplete: the download does not cover the whole window")


def _rx_for(df: pd.DataFrame, cfg: Config) -> tuple[dict[str, np.ndarray], str]:
    """Volatility expansion (study 004 definition) from public 5m candles covering the window."""
    from .data.sources import fetch_binance_spot
    from .data.store import KIND_HISTORICAL, build_panel
    from .engines.momentum import momentum_features
    step = 300_000
    lo = int(df["ts"].min()) - 3 * DAY_MS
    hi = int(df["ts"].max()) + step
    frames = {a: fetch_binance_spot(f"{a}{cfg.data.quote}", "5m", lo, hi) for a in sorted(df["asset"].unique())}
    panel = build_panel(frames, step, KIND_HISTORICAL, "binance", now_ms=hi + DAY_MS)
    require_candles(panel.ts, lo, int(df["ts"].max()), step)
    rx = momentum_features(panel).rx
    out = {}
    for j, a in enumerate(panel.assets):
        g = df[df["asset"] == a]
        out[a] = snapshot_rx(g["ts"].to_numpy(), panel.ts, rx[:, j], step)
    return out, fingerprint(panel_frame(panel), ["ts", *panel.assets])


def panel_frame(panel) -> pd.DataFrame:
    """Close prices as a frame (for the candle fingerprint)."""
    return pd.DataFrame({"ts": panel.ts, **{a: panel.close[:, j] for j, a in enumerate(panel.assets)}})


def status(cfg: Config | None = None, now_ms: int | None = None) -> dict:
    """Progress and data quality only. Reports no cost statistic (protocol: no interim looks)."""
    cfg = cfg or load_config()
    now_ms = now_ms or int(time.time() * 1000)
    df = load_v2(cfg)
    w = window(df, now_ms)
    q = {}
    if not df.empty:
        gaps = df.groupby("asset")["ts"].apply(lambda s: int((np.diff(np.sort(s.to_numpy())) > 180_000).sum()))
        q = {"gaps_over_3min": gaps.to_dict(),
             "levels_median": int(df["levels"].median()),
             "book_span_bps_min_median": round(float(df.groupby("asset")["book_span_bps"].median().min()), 2)}
    return {"study": "005", "window": w, "data_quality": q}


def analyze(cfg: Config | None = None, now_ms: int | None = None, write: bool = True) -> dict:
    cfg = cfg or load_config()
    now_ms = now_ms or int(time.time() * 1000)
    df = load_v2(cfg)
    if write and (OUT / "results.json").exists():
        raise SystemExit("study 005 has already been analysed; it is run once only (Amendment 1)")
    w = window(df, now_ms)
    if not w["complete"]:
        raise SystemExit(f"study 005 window not complete ({w.get('days_elapsed', 0)} of >= {MIN_DAYS} days, "
                         f"snapshots {w.get('snapshots_per_asset')}); no results before then (protocol)")
    win = df[(df["ts"] >= w["start_ts"]) & (df["ts"] < w["end_ts"])].reset_index(drop=True)
    rx, candle_fp = _rx_for(win, cfg)
    res = analyze_frame(win, rx)
    res.update({"study": "005", "input_fingerprint": fingerprint(win, ["asset", "ts", *COST_COLS]),
                "candle_fingerprint": candle_fp, "disclosure": DISCLOSURE, "amendments": [1, 2], "kind": "LIVE_PUBLIC_DATA", "window": w,
                "label": "UNDERPOWERED" if w["underpowered"] else "CONFIRMATORY",
                "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if write:
        save_once(OUT, res)
    return res


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.study005")
    ap.add_argument("cmd", choices=["status", "analyze"])
    args = ap.parse_args(argv)
    out = status() if args.cmd == "status" else analyze()
    print(json.dumps(out if args.cmd == "status" else {k: out[k] for k in ("label", "primary", "h2_volatility")},
                     indent=2))


if __name__ == "__main__":
    main()
