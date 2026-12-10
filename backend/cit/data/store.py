"""Local dataset storage (Parquet + JSON manifest) and the aligned multi-asset Panel."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from ..config import ROOT, Config
from .sources import FETCHERS, INTERVAL_MS
from .validate import validate_candles

KIND_HISTORICAL = "HISTORICAL"
KIND_SYNTHETIC = "SYNTHETIC"


def data_root(cfg: Config) -> Path:
    p = Path(cfg.data.data_dir)
    return p if p.is_absolute() else ROOT / p


def dataset_dir(cfg: Config, source: str | None = None) -> Path:
    base = data_root(cfg) / "raw" / (source or cfg.data.source) / cfg.data.interval
    return base / cfg.data.dataset if cfg.data.dataset else base


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _date_ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def fetch_dataset(cfg: Config, log: Callable[[str], None] = print) -> dict:
    """Download `days` of completed candles for every configured asset and write a manifest."""
    if cfg.data.source not in FETCHERS:
        raise ValueError(f"unknown historical source {cfg.data.source}")
    fetch = FETCHERS[cfg.data.source]
    step = INTERVAL_MS[cfg.data.interval]
    end_ms = (int(time.time() * 1000) // step) * step
    if cfg.data.end_date:
        end_ms = min(end_ms, _date_ms(cfg.data.end_date))
    start_ms = _date_ms(cfg.data.start_date) if cfg.data.start_date else end_ms - cfg.data.days * 86_400_000
    out_dir = dataset_dir(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"kind": KIND_HISTORICAL, "source": cfg.data.source, "interval": cfg.data.interval,
                "dataset": cfg.data.dataset or "default",
                "requested_start_ms": start_ms, "requested_end_ms": end_ms,
                "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "assets": {}}
    for asset in cfg.data.assets:
        symbol = f"{asset}{cfg.data.quote}"
        log(f"fetching {symbol} from {cfg.data.source} ...")
        df = fetch(symbol, cfg.data.interval, start_ms, end_ms)
        path = out_dir / f"{symbol}.parquet"
        df.to_parquet(path, index=False)
        _, rep = validate_candles(df, symbol, step, cfg.data.stale_after_minutes)
        manifest["assets"][asset] = {"symbol": symbol, "file": str(path.relative_to(ROOT)), "rows": len(df),
                                     "sha256_16": _sha(path), "validation": rep.to_dict()}
        log(f"  {symbol}: {len(df)} rows, missing={rep.missing_bars}, ok={rep.ok}")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def load_manifest(cfg: Config, source: str | None = None) -> dict | None:
    p = dataset_dir(cfg, source) / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else None


@dataclass
class Panel:
    """Time-aligned OHLCV matrices, shape (T, A). Invalid / missing bars are NaN."""
    ts: np.ndarray            # (T,) int64 ms, bar open time
    assets: list[str]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    quote_volume: np.ndarray
    kind: str                 # HISTORICAL | SYNTHETIC
    source: str
    step_ms: int
    reports: dict
    taker_buy_quote: np.ndarray | None = None   # quote volume of taker BUYS (Binance); not in fingerprint

    @property
    def valid(self) -> np.ndarray:
        return np.isfinite(self.open) & np.isfinite(self.high) & np.isfinite(self.low) \
            & np.isfinite(self.close) & np.isfinite(self.volume)

    def slice(self, a: int, b: int) -> "Panel":
        return Panel(self.ts[a:b], self.assets, self.open[a:b], self.high[a:b], self.low[a:b], self.close[a:b],
                     self.volume[a:b], self.quote_volume[a:b], self.kind, self.source, self.step_ms, self.reports,
                     None if self.taker_buy_quote is None else self.taker_buy_quote[a:b])

    def select_assets(self, names: list[str]) -> "Panel":
        """Same bars, only `names` (in that order). Per-asset arrays are copied column-wise."""
        idx = [self.assets.index(n) for n in names]
        return Panel(self.ts, list(names), self.open[:, idx], self.high[:, idx], self.low[:, idx], self.close[:, idx],
                     self.volume[:, idx], self.quote_volume[:, idx], self.kind, self.source, self.step_ms,
                     {n: self.reports.get(n) for n in names},
                     None if self.taker_buy_quote is None else self.taker_buy_quote[:, idx])

    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for arr in (self.ts, self.open, self.high, self.low, self.close, self.volume):
            h.update(np.ascontiguousarray(arr).tobytes())
        return h.hexdigest()[:16]


def build_panel(frames: dict[str, pd.DataFrame], step_ms: int, kind: str, source: str,
                stale_after_minutes: float = 15, now_ms: int | None = None) -> Panel:
    assets = list(frames)
    clean, reports = {}, {}
    for a, df in frames.items():
        c, rep = validate_candles(df, a, step_ms, stale_after_minutes, now_ms)
        clean[a], reports[a] = c.set_index("ts"), rep.to_dict()
    start = max(c.index.min() for c in clean.values())   # common window: every asset present
    end = min(c.index.max() for c in clean.values())
    grid = np.arange(start, end + step_ms, step_ms, dtype="int64")
    cols = ["open", "high", "low", "close", "volume", "quote_volume"]
    if all("taker_buy_quote" in c.columns for c in clean.values()):
        cols.append("taker_buy_quote")
    mats = {k: np.full((len(grid), len(assets)), np.nan) for k in cols}
    for j, a in enumerate(assets):
        c = clean[a].reindex(grid)
        for k in mats:
            mats[k][:, j] = c[k].to_numpy(dtype="float64")
    return Panel(ts=grid, assets=assets, kind=kind, source=source, step_ms=step_ms, reports=reports, **mats)


def load_panel(cfg: Config) -> Panel:
    d = dataset_dir(cfg)
    manifest = load_manifest(cfg)
    if manifest is None:
        raise FileNotFoundError(f"no dataset at {d}; run `python -m cit.cli fetch` first")
    frames = {}
    for asset in cfg.data.assets:
        p = d / f"{asset}{cfg.data.quote}.parquet"
        if not p.exists():
            raise FileNotFoundError(f"missing {p}")
        frames[asset] = pd.read_parquet(p)
    kind = manifest.get("kind", KIND_HISTORICAL)
    lo = int(pd.Timestamp(cfg.data.start_date, tz="UTC").value // 1_000_000) if cfg.data.start_date else None
    hi = int(pd.Timestamp(cfg.data.end_date, tz="UTC").value // 1_000_000) if cfg.data.end_date else None
    if lo is not None or hi is not None:
        frames = {a: f[(f["ts"] >= (lo if lo is not None else f["ts"].min())) &
                       (f["ts"] < (hi if hi is not None else f["ts"].max() + 1))] for a, f in frames.items()}
        if any(len(f) == 0 for f in frames.values()):
            raise ValueError("date range selects no data")
    return build_panel(frames, INTERVAL_MS[cfg.data.interval], kind, cfg.data.source,
                       cfg.data.stale_after_minutes)
