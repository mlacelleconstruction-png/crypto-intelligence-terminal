"""Public live market data (Phase 2). READ-ONLY.

Every request goes through `public_get`, which only allows HTTP GET to an allowlist of public
market-data paths and never sends credentials, signatures or account parameters. There is no
code path here (or anywhere in this repository) that can place, modify or cancel an order.

Verified 2026-12-10 from this machine (all HTTP 200, no key):
  * Binance spot   /api/v3/klines, /api/v3/depth
  * Binance USD-M  /fapi/v1/premiumIndex (mark, index, funding), /fapi/v1/openInterest
"""
from __future__ import annotations

import time
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests

from ..data.sources import INTERVAL_MS, USER_AGENT, _normalize

ALLOWED = {
    "api.binance.com": {"/api/v3/klines", "/api/v3/depth"},
    "fapi.binance.com": {"/fapi/v1/premiumIndex", "/fapi/v1/openInterest"},
}
FORBIDDEN_PARAMS = {"signature", "apikey", "api_key", "timestamp", "recvwindow", "listenkey"}


class FeedError(RuntimeError):
    pass


_session: requests.Session | None = None


def _sess() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = USER_AGENT
    return _session


def public_get(url: str, params: dict | None = None, timeout: float = 10.0):
    u = urlparse(url)
    if u.scheme != "https" or u.netloc not in ALLOWED or u.path not in ALLOWED[u.netloc]:
        raise FeedError(f"refusing non-allowlisted endpoint {u.netloc}{u.path}")
    if params and FORBIDDEN_PARAMS & {k.lower() for k in params}:
        raise FeedError("refusing to send authentication parameters")
    try:
        r = _sess().get(url, params=params, timeout=timeout)
    except requests.RequestException as e:
        raise FeedError(f"{u.netloc}{u.path}: {e}") from e
    if r.status_code != 200:
        raise FeedError(f"{u.netloc}{u.path}: HTTP {r.status_code} {r.text[:160]}")
    return r.json()


def recent_klines(symbol: str, interval: str = "5m", limit: int = 1000, start_ms: int | None = None,
                  now_ms: int | None = None) -> pd.DataFrame:
    """Completed candles only (close_time < now). Paginates forward from `start_ms` if given."""
    step = INTERVAL_MS[interval]
    now_ms = now_ms or int(time.time() * 1000)
    rows: list = []
    if start_ms is None:
        rows = public_get("https://api.binance.com/api/v3/klines",
                          {"symbol": symbol, "interval": interval, "limit": min(limit, 1000)})
    else:
        cur = start_ms
        while cur < now_ms:
            batch = public_get("https://api.binance.com/api/v3/klines",
                               {"symbol": symbol, "interval": interval, "startTime": cur, "limit": 1000})
            if not batch:
                break
            rows.extend(batch)
            cur = int(batch[-1][0]) + step
            if len(batch) < 1000:
                break
            time.sleep(0.15)
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "close_time",
                                     "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore"])
    if df.empty:
        return _normalize(df)
    df = df[df["close_time"].astype("int64") < now_ms]
    return _normalize(df)


COLLECTOR_VERSION = 2          # 2: impact costs per order size, censored depth (study 005)
IMPACT_SIZES_USD = {"1k": 1_000.0, "10k": 10_000.0, "100k": 100_000.0}


def impact_cost_bps(levels: np.ndarray, mid: float, notional: float, side: int) -> float | None:
    """Cost vs mid, in bp, of a market order spending/raising `notional` quote by walking the book.

    side=+1: buy against `levels` = asks (ascending); side=-1: sell into `levels` = bids (descending).
    Positive = worse than mid. None if the visible book cannot fill it (censored, never guessed)."""
    px, qty = levels[:, 0], levels[:, 1]
    quote = px * qty
    cum = np.cumsum(quote)
    if not len(cum) or cum[-1] < notional:
        return None
    i = int(np.searchsorted(cum, notional))            # level that completes the order
    prev = cum[i - 1] if i else 0.0
    base = (qty[:i].sum() if i else 0.0) + (notional - prev) / px[i]
    vwap = notional / base
    return float(side * (vwap - mid) / mid * 1e4)


def book_metrics(bids: list, asks: list, ts_ms: int) -> dict:
    """Spread, depth and impact cost from an L2 snapshot. Depth = quote value within x bp of mid,
    each side; None when the snapshot does not reach x bp on that side (unknown, not zero)."""
    b = np.array(bids, dtype=float).reshape(-1, 2)
    a = np.array(asks, dtype=float).reshape(-1, 2)
    if not len(b) or not len(a):
        raise FeedError("empty order book")
    bid, ask = float(b[0, 0]), float(a[0, 0])
    if not (0 < bid < ask):
        raise FeedError(f"crossed or invalid book bid={bid} ask={ask}")
    mid = (bid + ask) / 2
    bid_span = float((mid - b[-1, 0]) / mid * 1e4)
    ask_span = float((a[-1, 0] - mid) / mid * 1e4)
    out = {"ts": ts_ms, "collector": COLLECTOR_VERSION, "bid": bid, "ask": ask, "mid": mid,
           "spread_bps": (ask - bid) / mid * 1e4, "levels": int(min(len(b), len(a))),
           "book_span_bps": min(bid_span, ask_span)}
    for x in (5, 10, 25):
        bq = float((b[:, 0] * b[:, 1])[b[:, 0] >= mid * (1 - x / 1e4)].sum()) if bid_span >= x - 1e-6 else None
        aq = float((a[:, 0] * a[:, 1])[a[:, 0] <= mid * (1 + x / 1e4)].sum()) if ask_span >= x - 1e-6 else None
        out[f"bid_depth_{x}bp"], out[f"ask_depth_{x}bp"] = bq, aq
        out[f"imbalance_{x}bp"] = None if bq is None or aq is None else ((bq - aq) / (bq + aq) if bq + aq > 0 else 0.0)
    for name, usd in IMPACT_SIZES_USD.items():
        out[f"cost_buy_{name}_bps"] = impact_cost_bps(a, mid, usd, +1)
        out[f"cost_sell_{name}_bps"] = impact_cost_bps(b, mid, usd, -1)
    return out


def order_book(symbol: str, limit: int = 1000) -> dict:
    t = int(time.time() * 1000)
    d = public_get("https://api.binance.com/api/v3/depth", {"symbol": symbol, "limit": limit})
    return book_metrics(d["bids"], d["asks"], t)


def derivatives(symbol: str) -> dict:
    """Perpetual-futures context (mark/index basis, funding, open interest). Read-only."""
    p = public_get("https://fapi.binance.com/fapi/v1/premiumIndex", {"symbol": symbol})
    oi = public_get("https://fapi.binance.com/fapi/v1/openInterest", {"symbol": symbol})
    mark, index = float(p["markPrice"]), float(p["indexPrice"])
    return {"ts": int(p["time"]), "mark": mark, "index": index, "basis_bps": (mark - index) / index * 1e4,
            "funding_rate": float(p["lastFundingRate"]), "next_funding_ts": int(p["nextFundingTime"]),
            "open_interest": float(oi["openInterest"]), "open_interest_usd": float(oi["openInterest"]) * mark}
