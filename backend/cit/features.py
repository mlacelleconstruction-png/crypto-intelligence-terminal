"""Feature vectors and forward labels for the MEMORY engine.

At the close of bar t (decision time) for one asset:
    r_i   = ln(C_i / C_{i-1})                                  (5-minute log return)
    s_t   = std(r_{t-W} .. r_{t-1})                            (trailing scale, past only)
    x_t   = [r_{t-L+1}, ..., r_t] / s_t                        (L = 6 -> 30-minute pattern)
    y_t   = ln(C_{t+H} / C_t)                                  (H = 6 -> 30-minute forward label)
y_t is only *known* at the close of bar t+H; `label_ready = t + H` records that moment and the
MEMORY engine refuses to use a memory before label_ready + embargo <= query time.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import MemoryConfig
from .data.store import Panel


@dataclass
class FeatureSet:
    X: np.ndarray            # (N, L)
    y: np.ndarray            # (N,) forward log return, NaN when not computable
    asset: np.ndarray        # (N,) int asset index
    t: np.ndarray            # (N,) int bar index into the panel
    label_ready: np.ndarray  # (N,) int bar index at whose close y becomes known
    assets: list[str]
    ts: np.ndarray           # panel timestamps (T,)

    def __len__(self) -> int:
        return len(self.t)


def asset_features(close: np.ndarray, cfg: MemoryConfig) -> tuple[np.ndarray, np.ndarray]:
    """For a single close series (T,), return X (T, L) and y (T,). Rows with any NaN are invalid."""
    L, H, W = cfg.returns_per_vector, cfg.horizon_bars, cfg.vol_window
    c = pd.Series(close, dtype="float64")
    r = np.log(c).diff()
    if cfg.normalization == "trailing_vol":
        scale = r.rolling(W, min_periods=W).std(ddof=1).shift(1)
        scale = scale.where(scale > 0)
    else:
        scale = pd.Series(1.0, index=r.index)
    cols = [r.shift(L - 1 - i) for i in range(L)]          # oldest ... newest
    X = np.column_stack([col.to_numpy() for col in cols]) / scale.to_numpy()[:, None]
    y = (np.log(c.shift(-H)) - np.log(c)).to_numpy()
    return X, y


def build_features(panel: Panel, cfg: MemoryConfig) -> FeatureSet:
    Xs, ys, As, Ts = [], [], [], []
    T = len(panel.ts)
    for j in range(len(panel.assets)):
        X, y = asset_features(panel.close[:, j], cfg)
        ok = np.isfinite(X).all(axis=1)
        idx = np.nonzero(ok)[0]
        Xs.append(X[idx]); ys.append(y[idx]); As.append(np.full(len(idx), j)); Ts.append(idx)
    X = np.concatenate(Xs); y = np.concatenate(ys); a = np.concatenate(As); t = np.concatenate(Ts)
    order = np.lexsort((a, t))                              # chronological, then asset
    t = t[order]
    return FeatureSet(X=X[order], y=y[order], asset=a[order], t=t,
                      label_ready=t + cfg.horizon_bars, assets=list(panel.assets), ts=panel.ts)
