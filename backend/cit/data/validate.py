"""Market data validation. Invalid bars are never silently repaired: they are reported and
masked out (NaN) so that no feature, label or trade can be computed from them."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd


@dataclass
class ValidationReport:
    symbol: str
    rows: int
    first_ts: int | None
    last_ts: int | None
    duplicates: int = 0
    misaligned: int = 0
    missing_bars: int = 0
    nan_rows: int = 0
    non_positive: int = 0
    ohlc_inconsistent: int = 0
    zero_volume: int = 0
    newest_age_minutes: float | None = None
    stale: bool = False
    invalid_ts: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        # Tolerate a few missing bars (exchange maintenance) — they become NaN; reject structural faults.
        return self.rows > 0 and self.duplicates == 0 and self.misaligned == 0 and self.missing_bars <= 0.02 * self.rows

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        d["invalid_ts"] = d["invalid_ts"][:50]
        return d


def validate_candles(df: pd.DataFrame, symbol: str, step_ms: int, stale_after_minutes: float = 15,
                     now_ms: int | None = None) -> tuple[pd.DataFrame, ValidationReport]:
    """Returns (clean_df, report). clean_df is on a complete grid with invalid bars set to NaN."""
    rep = ValidationReport(symbol=symbol, rows=len(df), first_ts=None, last_ts=None)
    if df.empty:
        return df, rep
    rep.duplicates = int(df["ts"].duplicated().sum())
    df = df.drop_duplicates("ts").sort_values("ts")
    rep.misaligned = int((df["ts"] % step_ms != 0).sum())
    df = df[df["ts"] % step_ms == 0]
    rep.first_ts, rep.last_ts = int(df["ts"].iloc[0]), int(df["ts"].iloc[-1])
    grid = np.arange(rep.first_ts, rep.last_ts + step_ms, step_ms, dtype="int64")
    rep.missing_bars = int(len(grid) - len(df))
    df = df.set_index("ts").reindex(grid)
    df.index.name = "ts"

    price = df[["open", "high", "low", "close"]]
    nan_mask = price.isna().any(axis=1) | df["volume"].isna()
    nonpos = (price <= 0).any(axis=1)
    incons = (df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1)) \
        | (df["high"] < df["low"])
    rep.nan_rows = int(nan_mask.sum()) - rep.missing_bars
    rep.non_positive = int((nonpos & ~nan_mask).sum())
    rep.ohlc_inconsistent = int((incons & ~nan_mask).sum())
    rep.zero_volume = int(((df["volume"] == 0) & ~nan_mask).sum())
    bad = nan_mask | nonpos | incons
    rep.invalid_ts = [int(x) for x in df.index[bad & ~nan_mask]]
    df.loc[bad, ["open", "high", "low", "close", "volume", "quote_volume"]] = np.nan

    now_ms = now_ms or int(time.time() * 1000)
    rep.newest_age_minutes = round((now_ms - (rep.last_ts + step_ms)) / 60_000, 2)
    rep.stale = rep.newest_age_minutes > stale_after_minutes
    return df.reset_index(), rep
