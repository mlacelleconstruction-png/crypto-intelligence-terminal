"""SYNTHETIC fixtures. Output is always labelled kind=SYNTHETIC and must never be presented as
market history. Used for unit tests and for demonstrating the pipeline without network access."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .store import KIND_SYNTHETIC, Panel, build_panel


def synthetic_frames(assets: list[str], n_bars: int, step_ms: int = 300_000, seed: int = 0,
                     vol: float = 0.002, planted_edge: float = 0.0, corr: float = 0.5,
                     start_ms: int = 1_700_000_000_000 // 300_000 * 300_000) -> dict[str, pd.DataFrame]:
    """Correlated random-walk candles.

    planted_edge > 0 plants a known, learnable pattern: when the previous 3 returns were all
    positive, the next 6 returns get drift +planted_edge each (a momentum continuation). With
    planted_edge = 0 the series is a pure random walk with no predictable structure.
    """
    rng = np.random.default_rng(seed)
    A = len(assets)
    common = rng.standard_normal(n_bars)
    frames = {}
    for j, a in enumerate(assets):
        eps = np.sqrt(corr) * common + np.sqrt(1 - corr) * rng.standard_normal(n_bars)
        r = vol * eps
        if planted_edge:
            boost = 0
            for t in range(3, n_bars):
                if boost > 0:
                    r[t] += planted_edge
                    boost -= 1
                elif r[t - 1] > 0 and r[t - 2] > 0 and r[t - 3] > 0:
                    boost = 6
        close = 100.0 * (1 + j) * np.exp(np.cumsum(r))
        open_ = np.concatenate([[close[0] / np.exp(r[0])], close[:-1]])
        wig = np.abs(rng.standard_normal(n_bars)) * vol * 0.5
        high = np.maximum(open_, close) * (1 + wig)
        low = np.minimum(open_, close) * (1 - wig)
        volume = rng.uniform(500, 1500, n_bars)
        frames[a] = pd.DataFrame({
            "ts": start_ms + step_ms * np.arange(n_bars, dtype="int64"),
            "open": open_, "high": high, "low": low, "close": close, "volume": volume,
            "quote_volume": volume * close, "trades": np.nan, "taker_buy_base": np.nan, "taker_buy_quote": np.nan,
        })
    return frames


def synthetic_panel(assets: list[str], n_bars: int, **kw) -> Panel:
    step = kw.get("step_ms", 300_000)
    frames = synthetic_frames(assets, n_bars, **kw)
    last = int(frames[assets[0]]["ts"].iloc[-1]) + step
    return build_panel(frames, step, kind=KIND_SYNTHETIC, source="synthetic", now_ms=last)
