"""ORDER FLOW — taker (aggressor) flow features from candles. Deterministic and causal.

Binance reports, per bar, the quote volume bought by takers (market buys lifting the ask).
Sells by takers = total quote volume − taker buys. Definitions (study 007 protocol):

    tf_L(t) = 2 * sum(taker_buy_quote[t-L+1..t]) / sum(quote_volume[t-L+1..t]) - 1     in [-1, 1]
    z_L(t)  = (tf_L(t) - mean(tf_L[t-288..t-1])) / std(tf_L[t-288..t-1])

tf_L > 0: takers bought more than they sold over the last L bars. z_L compares that with the asset's
own previous 24 hours, so thresholds mean the same thing across assets and regimes.
Everything at bar t uses bars <= t only (known at the close of t).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.store import Panel

LOOKBACKS = (1, 6, 12)          # 5 min, 30 min, 1 h
NORM_WINDOW = 288               # previous 24 h


def taker_flow(panel: Panel, L: int) -> np.ndarray:
    if panel.taker_buy_quote is None:
        raise ValueError("panel has no taker_buy_quote (needs Binance candles)")
    buy = pd.DataFrame(panel.taker_buy_quote).rolling(L, min_periods=L).sum()
    tot = pd.DataFrame(panel.quote_volume).rolling(L, min_periods=L).sum()
    tf = 2 * buy / tot.where(tot > 0) - 1
    return tf.to_numpy()


def flow_z(panel: Panel, L: int, window: int = NORM_WINDOW) -> np.ndarray:
    tf = pd.DataFrame(taker_flow(panel, L))
    prior = tf.shift(1).rolling(window, min_periods=window)
    sd = prior.std(ddof=1)
    return ((tf - prior.mean()) / sd.where(sd > 0)).to_numpy()


def flow_features(panel: Panel) -> dict[int, np.ndarray]:
    return {L: flow_z(panel, L) for L in LOOKBACKS}


def flow_mask(z: np.ndarray, threshold: float, sign: int) -> np.ndarray:
    """Long-only signal. sign +1: buy after unusual taker BUYING (continuation);
    sign -1: buy after unusual taker SELLING (reversal)."""
    with np.errstate(invalid="ignore"):
        return (z >= threshold) if sign == 1 else (z <= -threshold)


# ----------------------------------------------------------------------------- toxicity (study 009)
TOX_N = (12, 48, 288)           # 1 h, 4 h, 1 day
TOX_WINDOW = 8640               # previous 30 days for the percentile


def toxicity(panel: Panel, n: int) -> np.ndarray:
    """tox_n(t) = sum |2B - V| / sum V over bars t-n+1..t: how one-sided aggressive trading was,
    regardless of direction, in [0, 1]."""
    if panel.taker_buy_quote is None:
        raise ValueError("panel has no taker_buy_quote (needs Binance candles)")
    v = pd.DataFrame(panel.quote_volume)
    imb = (2 * pd.DataFrame(panel.taker_buy_quote) - v).abs()
    num = imb.rolling(n, min_periods=n).sum()
    den = v.rolling(n, min_periods=n).sum()
    return (num / den.where(den > 0)).to_numpy()


def toxicity_pct(tox: np.ndarray, window: int = TOX_WINDOW) -> np.ndarray:
    """Fraction of the asset's previous `window` values (t-window..t-1, all required) strictly below
    tox(t). A rolling 'min' rank over window+1 values counts 1 + the number strictly smaller."""
    r = pd.DataFrame(tox).rolling(window + 1, min_periods=window + 1).rank(method="min")
    return ((r - 1) / window).to_numpy()
