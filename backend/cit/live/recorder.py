"""Append-only recorder for live public snapshots (order book metrics, perp funding / OI).

Files: data/live/<kind>/<YYYY-MM-DD>.jsonl, one JSON object per line with `asset` and `ts`.
These build the history that LIQUIDITY (measured spreads) and future studies need; Binance does
not provide historical order books, so this data only exists if we record it.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

from ..config import Config
from ..data.store import data_root

KINDS = ("orderbook", "derivatives")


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


def load(cfg: Config, kind: str, since_ms: int | None = None) -> pd.DataFrame:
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
    """LIQUIDITY: measured spread and depth per asset vs the backtest's cost assumption."""
    df = load(cfg, "orderbook", since_ms)
    if df.empty:
        return []
    assumed = cfg.execution.half_spread_bps * 2
    out = []
    for asset, g in df.groupby("asset"):
        out.append({"asset": asset, "snapshots": int(len(g)), "first_ts": int(g["ts"].min()),
                    "last_ts": int(g["ts"].max()),
                    "spread_bps_median": float(g["spread_bps"].median()),
                    "spread_bps_p90": float(g["spread_bps"].quantile(0.9)),
                    "assumed_spread_bps": assumed,
                    "depth_10bp_usd_median": float((g["bid_depth_10bp"] + g["ask_depth_10bp"]).median()),
                    "imbalance_10bp_mean": float(g["imbalance_10bp"].mean())})
    return out
