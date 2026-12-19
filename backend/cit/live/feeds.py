"""Public live market data (Phase 2). READ-ONLY.

Every request goes through `public_get` (JSON) or `public_get_file` (archive files), which only
allow HTTP GET to an allowlist of public market-data paths and never send credentials, signatures
or account parameters. There is no code path here (or anywhere in this repository) that can place,
modify or cancel an order.

Verified 2026-12-10 from this machine (all HTTP 200, no key):
  * Binance spot   /api/v3/klines, /api/v3/depth
  * Binance USD-M  /fapi/v1/premiumIndex (mark, index, funding), /fapi/v1/openInterest
  * Binance USD-M  /fapi/v1/fundingRate (funding history; added 2026-12-15 for study 015)
  * Wikimedia      per-article daily page views of English Wikipedia (added 2026-12-18 for study 018)
  * Binance archive data.binance.vision, monthly files of daily spot candles and their checksums
    (`public_get_file` only; added 2026-12-18 for study 019), and of hourly perpetual candles of the
    project's 8 coins (added 2026-12-19 for study 020)
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests

from ..data.sources import INTERVAL_MS, USER_AGENT, _normalize

ALLOWED = {
    "api.binance.com": {"/api/v3/klines", "/api/v3/depth"},
    "fapi.binance.com": {"/fapi/v1/premiumIndex", "/fapi/v1/openInterest", "/fapi/v1/fundingRate"},
}
# Hosts whose path carries the query: the whole path must match (no %-escapes, no extra segments).
ALLOWED_PATTERNS = {
    "wikimedia.org": re.compile(r"/api/rest_v1/metrics/pageviews/per-article/en\.wikipedia/all-access/user/"
                                r"[A-Za-z0-9_()-]+/daily/[0-9]{8}/[0-9]{8}"),
}
# Files, for `public_get_file` only. The folder and the file name must hold the same symbol.
FILE_PATTERNS = {
    "data.binance.vision": re.compile(r"/data/spot/monthly/klines/([A-Z0-9]+USDT)/1d/"
                                      r"\1-1d-20[0-9]{2}-(0[1-9]|1[0-2])\.zip(\.CHECKSUM)?"
                                      # study 020: hourly perpetual candles of the project's 8 coins
                                      r"|/data/futures/um/monthly/klines/((BTC|ETH|SOL|XRP|BNB|DOGE|ADA|LINK)USDT)/1h/"
                                      r"\4-1h-20[0-9]{2}-(0[1-9]|1[0-2])\.zip(\.CHECKSUM)?"
                                      # ... and the daily files for days that the monthly ones lack (Amendment 1)
                                      r"|/data/futures/um/daily/klines/((SOL|XRP)USDT)/1h/"
                                      r"\8-1h-2022-0[2-4]-[0-3][0-9]\.zip(\.CHECKSUM)?"),
}
MAX_FILE_BYTES = 2_000_000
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


# Retry with backoff for brief network faults (2026-12-11: ~13 "connection aborted" a day, each
# lost until the next cycle). Only fast, transient failures are retried: dropped/refused
# connections, HTTP 429 (honouring a short Retry-After) and 5xx. Timeouts are not retried (they
# already waited `timeout` s); 418 (IP ban) and other 4xx never are. Fixed delays, no jitter.
RETRY_DELAYS_S = (0.5, 1.5)
MAX_RETRY_AFTER_S = 5.0
_sleep = time.sleep                    # patched in tests


class _Transient(FeedError):
    def __init__(self, msg: str, wait: float = 0.0):
        super().__init__(msg)
        self.wait = wait


def _get_once(url: str, params: dict | None, timeout: float, read=lambda r: r.json(), **kw):
    u = urlparse(url)
    try:
        r = _sess().get(url, params=params, timeout=timeout, **kw)
    except requests.Timeout as e:
        raise FeedError(f"{u.netloc}{u.path}: {e}") from e
    except requests.ConnectionError as e:
        raise _Transient(f"{u.netloc}{u.path}: {e}") from e
    except requests.RequestException as e:
        raise FeedError(f"{u.netloc}{u.path}: {e}") from e
    if r.status_code == 200:
        return read(r)
    msg = f"{u.netloc}{u.path}: HTTP {r.status_code} {r.text[:160]}"
    if r.status_code == 429:
        try:
            wait = float(r.headers.get("Retry-After", 0))
        except ValueError:
            wait = 0.0
        if wait <= MAX_RETRY_AFTER_S:
            raise _Transient(msg, wait)
    elif 500 <= r.status_code < 600:
        raise _Transient(msg)
    raise FeedError(msg)


def with_retry(fn, delays=None):
    """Call fn(); on a transient FeedError wait and try again (len(delays) retries). The final
    error is raised as a plain FeedError noting the attempts, so callers handle it as before."""
    delays = RETRY_DELAYS_S if delays is None else delays
    for i in range(len(delays) + 1):
        try:
            return fn()
        except _Transient as e:
            if i == len(delays):
                raise FeedError(f"{e} (after {i + 1} attempts)") from e
            _sleep(max(delays[i], e.wait))


def _check(url: str, params: dict | None) -> None:
    u = urlparse(url)
    pattern = ALLOWED_PATTERNS.get(u.netloc)
    if u.scheme != "https" or not (u.path in ALLOWED.get(u.netloc, ()) or (pattern and pattern.fullmatch(u.path))):
        raise FeedError(f"refusing non-allowlisted endpoint {u.netloc}{u.path}")
    if params and FORBIDDEN_PARAMS & {k.lower() for k in params}:
        raise FeedError("refusing to send authentication parameters")


def public_get(url: str, params: dict | None = None, timeout: float = 10.0, retry: bool = True):
    _check(url, params)
    if not retry:
        try:
            return _get_once(url, params, timeout)
        except _Transient as e:
            raise FeedError(str(e)) from e
    return with_retry(lambda: _get_once(url, params, timeout))


def _check_file(url: str) -> None:
    u = urlparse(url)
    pattern = FILE_PATTERNS.get(u.netloc)                     # a port or user name is part of netloc: refused
    # The address must be nothing but host and path: urlparse drops an empty "?" or "#" and stray line breaks.
    if not (pattern and pattern.fullmatch(u.path)) or url != f"https://{u.netloc}{u.path}":
        raise FeedError(f"refusing non-allowlisted endpoint {u.netloc}{u.path}")


def public_get_file(url: str, timeout: float = 60.0) -> bytes:
    """The raw bytes of one allowlisted archive file. A redirect is an error, and so is a file above the size limit."""
    _check_file(url)
    body = with_retry(lambda: _get_once(url, None, timeout, read=lambda r: r.content, allow_redirects=False))
    if len(body) > MAX_FILE_BYTES:
        raise FeedError(f"{url}: {len(body)} bytes, above the limit of {MAX_FILE_BYTES}")
    return body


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
    url = "https://api.binance.com/api/v3/depth"
    params = {"symbol": symbol, "limit": limit}
    _check(url, params)

    def attempt():                     # timestamp taken per attempt, so a retry never back-dates
        t = int(time.time() * 1000)
        return t, _get_once(url, params, 10.0)

    t, d = with_retry(attempt)
    return book_metrics(d["bids"], d["asks"], t)


def derivatives(symbol: str) -> dict:
    """Perpetual-futures context (mark/index basis, funding, open interest). Read-only."""
    p = public_get("https://fapi.binance.com/fapi/v1/premiumIndex", {"symbol": symbol})
    oi = public_get("https://fapi.binance.com/fapi/v1/openInterest", {"symbol": symbol})
    mark, index = float(p["markPrice"]), float(p["indexPrice"])
    return {"ts": int(p["time"]), "mark": mark, "index": index, "basis_bps": (mark - index) / index * 1e4,
            "funding_rate": float(p["lastFundingRate"]), "next_funding_ts": int(p["nextFundingTime"]),
            "open_interest": float(oi["openInterest"]), "open_interest_usd": float(oi["openInterest"]) * mark}
