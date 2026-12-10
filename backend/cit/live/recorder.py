"""Append-only recorder for live public snapshots (order book metrics, perp funding / OI).

Files: data/live/<kind>/<YYYY-MM-DD>.jsonl, one JSON object per line with `asset` and `ts`. These
JSONL files are the source of truth (studies 005/006 were registered on them). After each append the
indexed SQLite mirror `data/live/market.db` is synced (cit/db.py); the dashboard reads the mirror,
the studies read the JSONL.
These build the history that LIQUIDITY (measured spreads) and future studies need; Binance does
not provide historical order books, so this data only exists if we record it.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .. import db
from ..config import Config
from ..data.store import data_root

KINDS = ("orderbook", "derivatives", "radar")


def live_dir(cfg: Config, kind: str) -> Path:
    if kind not in KINDS:
        raise ValueError(kind)
    d = data_root(cfg) / "live" / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def append(cfg: Config, kind: str, rows: list[dict]) -> None:
    if not rows:
        return
    day = time.strftime("%Y-%m-%d", time.gmtime(rows[0]["ts"] / 1000))
    with open(live_dir(cfg, kind) / f"{day}.jsonl", "a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    try:
        sync(cfg, kind)
    except Exception:                                   # the mirror is rebuildable; never lose the JSONL write
        pass


def market_db(cfg: Config) -> Path:
    return data_root(cfg) / "live" / "market.db"


def sync(cfg: Config, kind: str) -> int:
    """Bring the SQLite mirror up to date with the JSONL files of `kind`."""
    return db.sync_jsonl(market_db(cfg), kind, sorted(live_dir(cfg, kind).glob("*.jsonl")))


def load_indexed(cfg: Config, kind: str, since_ms: int | None = None) -> pd.DataFrame:
    """Same rows and values as `load`, from the indexed mirror (fast `since` queries). Syncs first.
    With `since_ms`, columns come from the returned rows only (`load` takes them from whole files),
    so a field absent from every returned row is omitted and column order can differ."""
    sync(cfg, kind)
    return db.load_snapshots(market_db(cfg), kind, since_ms)


def load(cfg: Config, kind: str, since_ms: int | None = None) -> pd.DataFrame:
    """Read the JSONL source of truth (used by the pre-registered studies)."""
    files = sorted(live_dir(cfg, kind).glob("*.jsonl"))
    if since_ms is not None:
        first = time.strftime("%Y-%m-%d", time.gmtime(since_ms / 1000))
        files = [f for f in files if f.stem >= first]
    frames = [pd.read_json(f, lines=True) for f in files if f.stat().st_size]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    return df[df["ts"] >= since_ms] if since_ms is not None else df


def liquidity_summary(cfg: Config, since_ms: int | None = None) -> list[dict]:
    """LIQUIDITY: measured spread, depth and $1k impact cost per asset vs the backtest assumption.

    Depth and impact cost come only from collector-v2 snapshots (1000 levels): v1 snapshots kept
    100 levels, which spanned ~3 bp for BTC, so their 10/25 bp depth was truncated."""
    df = load_indexed(cfg, "orderbook", since_ms)
    if df.empty:
        return []
    exe = cfg.execution
    assumed_cost = exe.half_spread_bps + exe.slippage_bps
    v2 = df["collector"].fillna(1).astype(int) >= 2 if "collector" in df else pd.Series(False, index=df.index)
    out = []
    for asset, g in df.groupby("asset"):
        g2 = g[v2.loc[g.index]]
        row = {"asset": asset, "snapshots": int(len(g)), "snapshots_v2": int(len(g2)),
               "first_ts": int(g["ts"].min()), "last_ts": int(g["ts"].max()),
               "spread_bps_median": float(g["spread_bps"].median()),
               "spread_bps_p90": float(g["spread_bps"].quantile(0.9)),
               "assumed_spread_bps": exe.half_spread_bps * 2, "assumed_cost_per_side_bps": assumed_cost,
               "cost_1k_bps_median": None, "cost_1k_bps_p90": None,
               "depth_10bp_usd_median": None, "imbalance_10bp_mean": None}
        if len(g2):
            c = pd.concat([g2["cost_buy_1k_bps"], g2["cost_sell_1k_bps"]]).astype(float).fillna(np.inf)
            d = (g2["bid_depth_10bp"].astype(float) + g2["ask_depth_10bp"].astype(float)).dropna()
            row.update(cost_1k_bps_median=_finite(c.median()), cost_1k_bps_p90=_finite(c.quantile(0.9)),
                       depth_10bp_usd_median=float(d.median()) if len(d) else None,
                       imbalance_10bp_mean=float(g2["imbalance_10bp"].astype(float).mean()))
        out.append(row)
    return out


def _finite(x: float) -> float | None:
    return float(x) if np.isfinite(x) else None
