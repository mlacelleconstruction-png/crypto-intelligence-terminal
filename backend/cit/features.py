"""Feature vectors and forward labels for the MEMORY engine.

At the close of bar t (decision time) for one asset:
    r_i   = ln(C_i / C_{i-1})                                  (5-minute log return)
    s_t   = std(r_{t-W} .. r_{t-1})                            (trailing scale, past only)
    x_t   = [r_{t-L+1}, ..., r_t] / s_t                        (L = 6 -> 30-minute pattern)
    y_t   = ln(C_{t+H} / C_t)                                  (forward label, H bars)
y_t is only *known* at the close of bar t+H; `label_ready = t + H` records that moment and the
MEMORY engine refuses to use a memory before label_ready + embargo <= query time.

Optional context features (feature_set = "returns6+context"), all causal, multiplied by
context_weight and appended to x_t:
    vol_regime  ln(std(r_{t-11..t}) / s_t), z-scored with trailing (past-only) mean/std
    volume_z    ln(1+V_t) z-scored against the previous `vol_window` bars
    tod_sin/cos time of day of the bar close
    btc_ret     BTC's last-L-bar return / (BTC s_t * sqrt(L))   (omitted if BTC not configured)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import MemoryConfig
from .data.store import Panel

CONTEXT_NAMES = ["vol_regime", "volume_z", "tod_sin", "tod_cos", "btc_ret"]


@dataclass
class FeatureSet:
    X: np.ndarray            # (N, D)
    y: np.ndarray            # (N,) forward log return, NaN when not computable
    asset: np.ndarray        # (N,) int asset index
    t: np.ndarray            # (N,) int bar index into the panel
    label_ready: np.ndarray  # (N,) int bar index at whose close y becomes known
    assets: list[str]
    ts: np.ndarray           # panel timestamps (T,)
    names: list[str] | None = None

    def __len__(self) -> int:
        return len(self.t)


def _trailing_z(x: pd.Series, window: int, min_periods: int) -> pd.Series:
    mu = x.rolling(window, min_periods=min_periods).mean().shift(1)
    sd = x.rolling(window, min_periods=min_periods).std(ddof=1).shift(1)
    return (x - mu) / sd.where(sd > 0)


def _returns_and_scale(close: np.ndarray, cfg: MemoryConfig) -> tuple[pd.Series, pd.Series]:
    c = pd.Series(close, dtype="float64")
    r = np.log(c).diff()
    if cfg.normalization == "trailing_vol":
        scale = r.rolling(cfg.vol_window, min_periods=cfg.vol_window).std(ddof=1).shift(1)
        scale = scale.where(scale > 0)
    else:
        scale = pd.Series(1.0, index=r.index)
    return r, scale


def asset_features(close: np.ndarray, cfg: MemoryConfig) -> tuple[np.ndarray, np.ndarray]:
    """For a single close series (T,), return X (T, L) and y (T,). Rows with any NaN are invalid."""
    L, H = cfg.returns_per_vector, cfg.horizon_bars
    r, scale = _returns_and_scale(close, cfg)
    cols = [r.shift(L - 1 - i) for i in range(L)]          # oldest ... newest
    X = np.column_stack([col.to_numpy() for col in cols]) / scale.to_numpy()[:, None]
    c = pd.Series(close, dtype="float64")
    y = (np.log(c.shift(-H)) - np.log(c)).to_numpy()
    return X, y


def context_features(panel: Panel, j: int, cfg: MemoryConfig, btc: tuple[pd.Series, pd.Series] | None) -> np.ndarray:
    """(T, n_context) causal context block for asset j (unweighted)."""
    W, L = cfg.vol_window, cfg.returns_per_vector
    r, scale = _returns_and_scale(panel.close[:, j], cfg)
    short = r.rolling(12, min_periods=12).std(ddof=1)
    vol_regime = _trailing_z(np.log(short / scale), 7 * W, W)
    logv = pd.Series(np.log1p(panel.volume[:, j]))
    volume_z = _trailing_z(logv, W, W)
    close_ms = panel.ts + panel.step_ms
    minute = (close_ms // 60_000) % 1440
    ang = 2 * np.pi * minute / 1440.0
    cols = [vol_regime.to_numpy(), volume_z.to_numpy(), np.sin(ang), np.cos(ang)]
    if btc is not None:
        br, bs = btc
        cols.append((br.rolling(L, min_periods=L).sum() / (bs * np.sqrt(L))).to_numpy())
    return np.column_stack(cols)


def build_features(panel: Panel, cfg: MemoryConfig) -> FeatureSet:
    use_ctx = cfg.feature_set == "returns6+context"
    btc = None
    if use_ctx and "BTC" in panel.assets:
        btc = _returns_and_scale(panel.close[:, panel.assets.index("BTC")], cfg)
    names = [f"r{i}" for i in range(cfg.returns_per_vector)]
    if use_ctx:
        names += CONTEXT_NAMES[: 4 + (btc is not None)]
    Xs, ys, As, Ts = [], [], [], []
    for j in range(len(panel.assets)):
        X, y = asset_features(panel.close[:, j], cfg)
        if use_ctx:
            X = np.hstack([X, cfg.context_weight * context_features(panel, j, cfg, btc)])
        ok = np.isfinite(X).all(axis=1)
        idx = np.nonzero(ok)[0]
        Xs.append(X[idx]); ys.append(y[idx]); As.append(np.full(len(idx), j)); Ts.append(idx)
    X = np.concatenate(Xs); y = np.concatenate(ys); a = np.concatenate(As); t = np.concatenate(Ts)
    order = np.lexsort((a, t))                              # chronological, then asset
    t = t[order]
    return FeatureSet(X=X[order], y=y[order], asset=a[order], t=t,
                      label_ready=t + cfg.horizon_bars, assets=list(panel.assets), ts=panel.ts, names=names)
