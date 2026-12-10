"""MOMENTUM — trend, acceleration, breakout, volume expansion and volatility expansion.

Definitions are fixed in reports/study_004_protocol.md. Every value at bar t uses only data up
to the close of bar t (vectorised with trailing windows that end at t or t−1); see the
perturbation test in tests/test_momentum.py.

    r_t      = ln(C_t / C_{t-1})
    sigma_t  = std(r_{t-288 .. t-1})
    trend(L) = (ln C_t − ln C_{t-L}) / (sigma_t · sqrt(L))
    accel(L) = trend_t(L) − trend_{t-L}(L)
    breakout(N) = +1 if C_t > max(High_{t-N .. t-1}), −1 if C_t < min(Low_{t-N .. t-1}), else 0
    vx_t     = mean(QuoteVol_{t-5 .. t}) / mean(QuoteVol_{t-293 .. t-6})
    rx_t     = std(r_{t-11 .. t}) / sigma_t
    rel(L)   = (R_t(a) − mean_b R_t(b)) / (sigma_t(a) · sqrt(L)),  R_t = ln C_t − ln C_{t-L}
               (study 008; mean over assets with a value, undefined with fewer than 3)

Longer lookbacks (study 008: trend 288/2016, breakout 2016, rel 48/288/2016) are computed only
when requested, so the default feature set is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..data.store import Panel

LOOKBACKS = (6, 12, 48)
BREAKOUT_N = (48, 288)
FAMILIES = ("trend", "accel", "breakout", "rel")
ALLOWED = {"trend": (6, 12, 48, 288, 2016), "accel": (6, 12, 48), "breakout": (48, 288, 2016),
           "rel": (48, 288, 2016)}
GATES = ("none", "volume", "volatility")


@dataclass
class MomentumFeatures:
    trend: dict[int, np.ndarray]       # L -> (T, A)
    accel: dict[int, np.ndarray]
    breakout: dict[int, np.ndarray]    # N -> (T, A) in {-1, 0, +1}, NaN when undefined
    vx: np.ndarray
    rx: np.ndarray
    sigma: np.ndarray
    rel: dict[int, np.ndarray] = None  # L -> (T, A); study 008

    def signal(self, family: str, param: int) -> np.ndarray:
        return getattr(self, family)[param]


def momentum_features(panel: Panel, vol_window: int = 288, extra: tuple[tuple[str, int], ...] = ()) -> MomentumFeatures:
    """Default study-004 features, plus any (family, param) in `extra` (study 008 lookbacks)."""
    for fam, prm in extra:
        if prm not in ALLOWED.get(fam, ()):
            raise ValueError(f"momentum: {fam}({prm}) not available")
    lookbacks = sorted(set(LOOKBACKS) | {p for f, p in extra if f == "trend"})
    breakout_n = sorted(set(BREAKOUT_N) | {p for f, p in extra if f == "breakout"})
    rel_l = sorted({p for f, p in extra if f == "rel"})
    c = pd.DataFrame(panel.close)
    lc = np.log(c)
    r = lc.diff()
    sigma = r.rolling(vol_window, min_periods=vol_window).std(ddof=1).shift(1)
    sigma = sigma.where(sigma > 0)
    trend, accel, brk, rel = {}, {}, {}, {}
    for L in lookbacks:
        z = (lc - lc.shift(L)) / (sigma * np.sqrt(L))
        trend[L] = z.to_numpy()
        if L in LOOKBACKS:
            accel[L] = (z - z.shift(L)).to_numpy()
    for L in rel_l:
        R = lc - lc.shift(L)
        mkt = R.mean(axis=1).where(R.notna().sum(axis=1) >= 3)
        rel[L] = (R.sub(mkt, axis=0) / (sigma * np.sqrt(L))).to_numpy()
    hi, lo = pd.DataFrame(panel.high), pd.DataFrame(panel.low)
    for N in breakout_n:
        mx = hi.rolling(N, min_periods=N).max().shift(1)
        mn = lo.rolling(N, min_periods=N).min().shift(1)
        b = np.where(c > mx, 1.0, np.where(c < mn, -1.0, 0.0))
        b[(mx.isna() | mn.isna() | c.isna()).to_numpy()] = np.nan
        brk[N] = b
    qv = pd.DataFrame(panel.quote_volume)
    base = qv.shift(6).rolling(288, min_periods=288).mean()
    vx = (qv.rolling(6, min_periods=6).mean() / base.where(base > 0)).to_numpy()
    rx = (r.rolling(12, min_periods=12).std(ddof=1) / sigma).to_numpy()
    return MomentumFeatures(trend, accel, brk, vx, rx, sigma.to_numpy(), rel)


def features_for(panel: Panel, mo) -> MomentumFeatures:
    """Features needed by a [momentum] config (default set + its own family/param)."""
    return momentum_features(panel, mo.vol_window, ((mo.family, mo.param),))


def lookback_bars(family: str, param: int) -> int:
    return 2 * param if family == "accel" else param


def signal_mask(f: MomentumFeatures, family: str, param: int, threshold: float, gate: str,
                sign: int, gate_level: float = 1.5) -> np.ndarray:
    """(T, A) bool: long candidates. sign +1 = continuation, −1 = reversal (buy the loser)."""
    if family not in FAMILIES or gate not in GATES or sign not in (1, -1):
        raise ValueError("invalid momentum configuration")
    s = f.signal(family, param)
    thr = 1.0 if family == "breakout" else threshold
    with np.errstate(invalid="ignore"):
        m = (s * sign) >= thr
        if gate == "volume":
            m &= f.vx >= gate_level
        elif gate == "volatility":
            m &= f.rx >= gate_level
    return m & np.isfinite(s)


def walk_forward_mean(t: np.ndarray, y: np.ndarray, horizon: int, min_samples: int) -> np.ndarray:
    """For each row i: mean of y_j over earlier rows whose label was known by t_i (t_j + H <= t_i).
    NaN until `min_samples` such labels exist. Causal by construction."""
    elig = t + horizon
    known = np.isfinite(y)
    order = np.argsort(elig, kind="stable")
    e_sorted, y_sorted = elig[order], np.where(known, y, 0.0)[order]
    cs = np.concatenate([[0.0], np.cumsum(y_sorted)])
    cn = np.concatenate([[0], np.cumsum(known[order])])
    k = np.searchsorted(e_sorted, t, side="right")
    n = cn[k]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n >= min_samples, cs[k] / np.maximum(n, 1), np.nan)
