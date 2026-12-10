"""Public historical candle sources (no API keys, no private endpoints).

Verified 2026-12-08 against the live public endpoints (see reports/data_source_survey.md):
  * Binance spot  GET /api/v3/klines            1000 candles/request, paginates back years.  PRIMARY.
  * Bybit spot    GET /v5/market/kline          1000 candles/request, paginates back.        FALLBACK.
  * Kraken        GET /0/public/OHLC            returns only the most recent 720 candles.     too shallow for 80d @5m
  * Hyperliquid   POST /info candleSnapshot     only the most recent 5000 candles (~17d @5m). too shallow for 80d @5m
Kraken / Hyperliquid are kept as Phase 2 candidates for live public data.
"""
from __future__ import annotations

import time
from typing import Callable

import numpy as np
import pandas as pd
import requests

INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}
COLUMNS = ["ts", "open", "high", "low", "close", "volume", "quote_volume", "trades",
           "taker_buy_base", "taker_buy_quote"]
USER_AGENT = "cit-research/0.1"


class DataSourceError(RuntimeError):
    pass


def _get(session: requests.Session, url: str, params: dict, retries: int = 4) -> requests.Response:
    last = None
    for attempt in range(retries):
        try:
            r = session.get(url, params=params, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                last = DataSourceError(f"HTTP {r.status_code}: {r.text[:200]}")
                time.sleep(2 ** attempt)
                continue
            if r.status_code != 200:
                raise DataSourceError(f"HTTP {r.status_code}: {r.text[:200]}")
            return r
        except requests.RequestException as e:  # network hiccup
            last = e
            time.sleep(2 ** attempt)
    raise DataSourceError(f"request failed after {retries} attempts: {last}")


def fetch_binance_spot(symbol: str, interval: str, start_ms: int, end_ms: int,
                       progress: Callable[[int, int], None] | None = None) -> pd.DataFrame:
    """Completed klines with open time in [start_ms, end_ms)."""
    step = INTERVAL_MS[interval]
    url = "https://api.binance.com/api/v3/klines"
    rows: list[list] = []
    cursor = start_ms
    with requests.Session() as s:
        s.headers["User-Agent"] = USER_AGENT
        while cursor < end_ms:
            batch = _get(s, url, {"symbol": symbol, "interval": interval, "startTime": cursor,
                                  "endTime": end_ms - 1, "limit": 1000}).json()
            if not batch:
                break
            rows.extend(batch)
            cursor = int(batch[-1][0]) + step
            if progress:
                progress(min(cursor, end_ms) - start_ms, end_ms - start_ms)
            time.sleep(0.15)  # stay far below the public rate limit
    if not rows:
        raise DataSourceError(f"no Binance data for {symbol}")
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "close_time",
                                     "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore"])
    now_ms = int(time.time() * 1000)
    df = df[df["close_time"].astype("int64") < now_ms]  # drop the still-forming candle
    return _normalize(df)


def fetch_bybit_spot(symbol: str, interval: str, start_ms: int, end_ms: int,
                     progress: Callable[[int, int], None] | None = None) -> pd.DataFrame:
    step = INTERVAL_MS[interval]
    url = "https://api.bybit.com/v5/market/kline"
    iv = {"1m": "1", "5m": "5", "15m": "15", "1h": "60"}[interval]
    rows: list[list] = []
    cursor = start_ms
    with requests.Session() as s:
        s.headers["User-Agent"] = USER_AGENT
        while cursor < end_ms:
            chunk_end = min(end_ms - 1, cursor + 1000 * step - 1)
            j = _get(s, url, {"category": "spot", "symbol": symbol, "interval": iv,
                              "start": cursor, "end": chunk_end, "limit": 1000}).json()
            if j.get("retCode") != 0:
                raise DataSourceError(f"Bybit error: {j.get('retMsg')}")
            rows.extend(j["result"]["list"])
            cursor = chunk_end + 1
            if progress:
                progress(cursor - start_ms, end_ms - start_ms)
            time.sleep(0.15)
    if not rows:
        raise DataSourceError(f"no Bybit data for {symbol}")
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "quote_volume"])
    df["ts"] = df["ts"].astype("int64")
    now_ms = int(time.time() * 1000)
    df = df[df["ts"] + step <= now_ms]
    for c in ("trades", "taker_buy_base", "taker_buy_quote"):
        df[c] = np.nan
    return _normalize(df)


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame({c: df[c] for c in COLUMNS})
    out["ts"] = out["ts"].astype("int64")
    for c in COLUMNS[1:]:
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    return out.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


FETCHERS = {"binance_spot": fetch_binance_spot, "bybit_spot": fetch_bybit_spot}
