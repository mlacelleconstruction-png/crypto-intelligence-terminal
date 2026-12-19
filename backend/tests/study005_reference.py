"""Second, independent implementation of study 005's pre-registered calculation.

Written from the text of `reports/study_005_protocol.md` (with Amendment 1) and, for rx, of
`reports/study_004_protocol.md`, before the author had read `cit/study005.py` or
`cit/engines/momentum.py`. It exists to cross-check the one-shot result of study 005, so it must
stay independent: import nothing from `cit` here. It reads no files and fetches nothing.

Readings chosen where the protocol leaves room (each is marked R1..R6 in the code):
R1  A snapshot belongs to the window when start <= ts < end; the same rule counts the 10,080.
R2  "The 28th day (that midnight)" is the first UTC midnight >= start + 28 days, by analogy with
    the 14-day rule. If the coverage rule is met at that very midnight, it is not underpowered.
R3  The bar completed last before a snapshot is found on the fixed 5-minute grid. A bar that ends
    exactly at the snapshot's timestamp counts as completed. If that bar is missing, rx is unknown.
R4  Unknown rx is neither high-vol nor normal.
R5  "Snapshots" in ">= 200 high-vol snapshots" counts snapshots, not pooled buy/sell costs, and a
    snapshot whose cost is censored still counts.
R6  Both standard deviations are sample standard deviations (n - 1), as study 004 says for sigma.
"""

import math
from bisect import bisect_left

import numpy as np
import pandas as pd

DAY_MS = 24 * 60 * 60 * 1000
BAR_MS = 5 * 60 * 1000
ASSUMED_BPS = 3.0
NEEDED_SNAPSHOTS = 7 * 24 * 60
HIGH_VOL_RX = 1.5
MATERIAL_RATIO = 1.5
MATERIAL_SNAPSHOTS = 200


# ---------------------------------------------------------------- window

def _midnight_at_or_after(ms: int) -> int:
    return -(-ms // DAY_MS) * DAY_MS


def window_end(snaps: pd.DataFrame, now_ms: int, n_assets: int = 8) -> dict:
    """The mechanical window. `n_assets` is the protocol's 8: "every asset" means all of them."""
    times: dict[str, list[int]] = {}
    for asset, ts in zip(snaps["asset"], snaps["ts"]):
        times.setdefault(asset, []).append(int(ts))
    if not times:
        return {"start": None, "end": None, "underpowered": False}
    for ts_list in times.values():
        ts_list.sort()
    start = min(ts_list[0] for ts_list in times.values())
    midnight = _midnight_at_or_after(start + 14 * DAY_MS)
    forced = _midnight_at_or_after(start + 28 * DAY_MS)  # R2
    while midnight <= forced and midnight <= now_ms:
        # bisect_left = number of snapshots strictly before midnight (R1)
        enough = sum(bisect_left(t, midnight) >= NEEDED_SNAPSHOTS for t in times.values())
        if enough >= n_assets:
            return {"start": start, "end": midnight, "underpowered": False}
        if midnight == forced:
            return {"start": start, "end": midnight, "underpowered": True}
        midnight += DAY_MS
    return {"start": start, "end": None, "underpowered": False}


def window_rows(snaps: pd.DataFrame, window: dict) -> pd.DataFrame:
    """The rows the analysis may use, in their original order (R1)."""
    ts = snaps["ts"].to_numpy()
    return snaps[(ts >= window["start"]) & (ts < window["end"])]


# ---------------------------------------------------------------- volatility state

def _sample_std(x: np.ndarray) -> float:
    d = x - x.sum() / len(x)
    return math.sqrt(float(d @ d) / (len(x) - 1))


def expansion(close: np.ndarray) -> np.ndarray:
    """rx_t = std(r[t-11..t]) / std(r[t-288..t-1]); NaN unless every one of those returns is known."""
    close = np.asarray(close, dtype=float)
    rx = np.full(len(close), np.nan)
    r = np.full(len(close), np.nan)
    for t in range(1, len(close)):
        if close[t] > 0 and close[t - 1] > 0:
            r[t] = math.log(close[t] / close[t - 1])
    for t in range(289, len(close)):  # r[0] does not exist, so the first full sigma is at t = 289
        prior, last = r[t - 288:t], r[t - 11:t + 1]
        if np.isnan(prior).any() or np.isnan(last).any():
            continue
        sigma = _sample_std(prior)
        if sigma > 0:
            rx[t] = _sample_std(last) / sigma
    return rx


def rx_at(snap_ts: np.ndarray, bar_ts: np.ndarray, rx: np.ndarray) -> np.ndarray:
    """rx of the last 5m bar completed before each snapshot; `bar_ts` are bar open times (R3)."""
    by_open = {int(b): float(v) for b, v in zip(bar_ts, rx)}
    return np.array([by_open.get(int(s) // BAR_MS * BAR_MS - BAR_MS, math.nan) for s in snap_ts],
                    dtype=float)


# ---------------------------------------------------------------- costs

def _quantile(ordered: list[float], percent: int) -> float:
    """Inverted CDF: the smallest observed value with at least `percent` % of the sample <= it."""
    if not ordered:
        return math.nan
    rank = (len(ordered) * percent + 99) // 100  # ceil(n * p), in integers
    return ordered[max(rank, 1) - 1]


def _cost(x) -> float:
    """Censored (None/NaN) counts as plus infinity."""
    return math.inf if x is None or x != x else float(x)


def _ratio(a: float, b: float) -> float:
    if a != a or b != b or b == 0 or (math.isinf(a) and math.isinf(b)):
        return math.nan
    return a / b


def reference(snaps: pd.DataFrame, rx_by_asset: dict, notional: str = "1k") -> dict:
    """Verdict, H2 and adopted cost per asset. `snaps` must already be cut to the window."""
    rows: dict[str, list[tuple[float, float]]] = {}
    for asset, buy, sell in zip(snaps["asset"], snaps[f"cost_buy_{notional}_bps"],
                                snaps[f"cost_sell_{notional}_bps"]):
        rows.setdefault(asset, []).append((_cost(buy), _cost(sell)))

    out = {}
    for asset, costs in rows.items():
        state = rx_by_asset[asset]
        if len(state) != len(costs):
            raise ValueError(f"{asset}: {len(state)} rx values for {len(costs)} snapshots")
        pooled, high, normal = [], [], []
        n_high = n_normal = 0
        for (buy, sell), v in zip(costs, state):
            pooled += (buy, sell)
            if v >= HIGH_VOL_RX:
                high += (buy, sell)
                n_high += 1
            elif v < HIGH_VOL_RX:  # NaN fails both comparisons (R4)
                normal += (buy, sell)
                n_normal += 1
        pooled.sort()
        high.sort()
        normal.sort()

        median, p75, p90 = (_quantile(pooled, p) for p in (50, 75, 90))
        if p90 <= ASSUMED_BPS:
            verdict = "ADEQUATE"
        elif median <= ASSUMED_BPS:
            verdict = "BORDERLINE"
        else:
            verdict = "OPTIMISTIC"

        med_high, med_normal = _quantile(high, 50), _quantile(normal, 50)
        ratio = _ratio(med_high, med_normal)
        material = ratio > MATERIAL_RATIO and n_high >= MATERIAL_SNAPSHOTS  # R5
        base = max(ASSUMED_BPS, p75)
        adopted = max(base, _quantile(high, 75)) if material else base
        out[asset] = {
            "median": median, "p75": p75, "p90": p90, "verdict": verdict,
            "n_high_vol": n_high, "n_normal": n_normal,
            "median_high_vol": med_high, "median_normal": med_normal,
            "ratio": ratio, "material": bool(material),
            "decision_relevant": adopted > base, "adopted": adopted,
        }
    return out
