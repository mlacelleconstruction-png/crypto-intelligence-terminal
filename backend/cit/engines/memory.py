"""MEMORY engine — weighted K-nearest-neighbour historical pattern recognition.

For a query vector x_q at the close of bar q:
  * eligible memories  M_q = { i : label_ready_i + embargo <= q,  y_i known }
    (this alone rules out self-matching, overlapping feature windows and unknown labels)
  * neighbours         K nearest of M_q by Euclidean distance d_i = ||x_i - x_q||
                       (optionally de-duplicated so overlapping windows of one asset — or one
                       timestamp across assets — cannot fill the neighbour set)
  * weights            w_i = exp(-d_i^2 / h^2)
  * p_up   = sum w[y>0] / sum w        p_down = sum w[y<0] / sum w
  * E[r]   = sum w y / sum w
  * n_eff  = (sum w)^2 / sum w^2        (Kish effective sample size)
  * n_eff_cluster: Kish size after summing weights within the same H-bar time cluster, a more
    honest count when neighbours come from correlated assets at the same moment.
  * class  NOVEL if mean d > novelty_threshold
           MATCH if |0.5 (p_up - p_down)| >= agreement_threshold
           SPLIT otherwise
All thresholds are experimental parameters.

Speed: a KD-tree over memories eligible at block start is rebuilt every `rebuild_every_bars`;
memories that became eligible inside the block are brute-forced and merged, so results are
exact (tests compare against pure brute force).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.neighbors import KDTree

from ..config import MemoryConfig
from ..features import FeatureSet

CLASS_MATCH, CLASS_SPLIT, CLASS_NOVEL = "MATCH", "SPLIT", "NOVEL"


@dataclass
class NeighbourStats:
    p_up: float
    p_down: float
    dir_score: float
    exp_ret: float
    mean_dist: float
    min_dist: float
    n: int
    n_eff: float
    n_eff_cluster: float
    cls: str
    direction: int
    weights_underflow: bool


def summarize(d: np.ndarray, y: np.ndarray, t: np.ndarray, cfg: MemoryConfig) -> NeighbourStats:
    n = len(d)
    if n == 0:
        return NeighbourStats(np.nan, np.nan, 0.0, np.nan, np.inf, np.inf, 0, 0.0, 0.0, CLASS_NOVEL, 0, False)
    # Every statistic below is invariant to a common scale factor on w, so the weights are computed
    # as exp(-(d^2 - d_min^2)/h^2) = exp(-d^2/h^2) * const. This avoids floating-point underflow for
    # far-away neighbours without changing any result.
    raw_sum = np.exp(-(d ** 2) / cfg.bandwidth ** 2).sum()
    underflow = not raw_sum > 0
    w = np.exp(-(d ** 2 - d.min() ** 2) / cfg.bandwidth ** 2)
    sw = w.sum()
    p_up = float(w[y > 0].sum() / sw)
    p_down = float(w[y < 0].sum() / sw)
    exp_ret = float((w * y).sum() / sw)
    n_eff = float(sw ** 2 / (w ** 2).sum())
    clusters = t // max(cfg.horizon_bars, 1)
    _, inv = np.unique(clusters, return_inverse=True)
    cw = np.bincount(inv, weights=w)
    n_eff_c = float(cw.sum() ** 2 / (cw ** 2).sum())
    mean_d = float(d.mean())
    score = 0.5 * (p_up - p_down)
    if mean_d > cfg.novelty_threshold:
        cls, direction = CLASS_NOVEL, 0
    elif abs(score) >= cfg.agreement_threshold:
        cls, direction = CLASS_MATCH, (1 if score > 0 else -1)
    else:
        cls, direction = CLASS_SPLIT, 0
    return NeighbourStats(p_up, p_down, score, exp_ret, mean_d, float(d.min()), n, n_eff, n_eff_c, cls,
                          direction, underflow)


def _dedupe(order_idx: np.ndarray, fs: FeatureSet, cfg: MemoryConfig) -> np.ndarray:
    """Keep the closest candidate per (asset, time bucket) or per time bucket, preserving order."""
    if cfg.dedupe == "none" or len(order_idx) == 0:
        return order_idx
    sep = max(cfg.min_neighbor_separation_bars, 1)
    bucket = fs.t[order_idx] // sep
    key = bucket * 10_000 + fs.asset[order_idx] if cfg.dedupe == "asset_time" else bucket
    _, first = np.unique(key, return_index=True)
    return order_idx[np.sort(first)]


class MemoryEngine:
    name = "MEMORY"

    def __init__(self, fs: FeatureSet, cfg: MemoryConfig):
        self.fs, self.cfg = fs, cfg
        known = np.isfinite(fs.y)
        self.eligible_from = fs.label_ready + cfg.embargo_bars          # bar index
        bank = np.nonzero(known)[0]
        self.bank = bank[np.argsort(self.eligible_from[bank], kind="stable")]
        self.bank_e = self.eligible_from[self.bank]
        self.collect: list[tuple[int, np.ndarray]] | None = None

    def neighbour_matrix(self, query_idx: np.ndarray, progress=None) -> tuple[pd.DataFrame, np.ndarray]:
        """Evaluate and also return an (n, k) matrix of neighbour fs-indices (−1 padded), in the
        row order of the returned DataFrame. Used by research studies to re-score many (k, h,
        threshold) settings without repeating the search: the first k' columns are exactly the
        k'-nearest result for any k' <= k (de-duplication is prefix-stable)."""
        self.collect = []
        try:
            df = self.evaluate(query_idx, progress)
            got = dict(self.collect)
        finally:
            self.collect = None
        M = np.full((len(df), self.cfg.k), -1, dtype=np.int64)
        for r, qi in enumerate(df["fs_index"].to_numpy() if len(df) else []):
            nb = got[int(qi)]
            M[r, : len(nb)] = nb
        return df, M

    # -- eligibility ---------------------------------------------------------------------------
    def eligible_count(self, q_bar: int, asset: int | None = None) -> int:
        pos = int(np.searchsorted(self.bank_e, q_bar, side="right"))
        if asset is None or self.cfg.pool_assets:
            return pos
        return int((self.fs.asset[self.bank[:pos]] == asset).sum())

    def _bank_slice(self, a: int, b: int, asset: int | None) -> np.ndarray:
        idx = self.bank[a:b]
        if asset is not None and not self.cfg.pool_assets:
            idx = idx[self.fs.asset[idx] == asset]
        return idx

    # -- exact single query (brute force) -------------------------------------------------------
    def neighbours_bruteforce(self, qi: int) -> tuple[np.ndarray, np.ndarray]:
        fs, cfg = self.fs, self.cfg
        q_bar = int(fs.t[qi])
        pos = int(np.searchsorted(self.bank_e, q_bar, side="right"))
        cand = self._bank_slice(0, pos, int(fs.asset[qi]))
        d = np.linalg.norm(fs.X[cand] - fs.X[qi], axis=1)
        o = np.lexsort((cand, d))
        kept = _dedupe(cand[o], fs, cfg)[: cfg.k]
        return kept, np.linalg.norm(fs.X[kept] - fs.X[qi], axis=1)

    def explain(self, qi: int) -> dict:
        """Full detail for one decision (used by the dashboard / audit)."""
        fs = self.fs
        idx, d = self.neighbours_bruteforce(qi)
        st = summarize(d, fs.y[idx], fs.t[idx], self.cfg)
        w = np.exp(-(d ** 2) / self.cfg.bandwidth ** 2)
        return {
            "query": {"fs_index": int(qi), "asset": fs.assets[int(fs.asset[qi])], "bar": int(fs.t[qi]),
                      "ts": int(fs.ts[fs.t[qi]]), "vector": fs.X[qi].round(6).tolist()},
            "stats": st.__dict__,
            "bank_size": self.eligible_count(int(fs.t[qi]), int(fs.asset[qi])),
            "neighbours": [
                {"fs_index": int(i), "asset": fs.assets[int(fs.asset[i])], "ts": int(fs.ts[fs.t[i]]),
                 "distance": float(dd), "weight": float(ww), "forward_return": float(fs.y[i]),
                 "vector": fs.X[i].round(6).tolist()}
                for i, dd, ww in zip(idx, d, w)
            ],
        }

    # -- walk-forward batch evaluation -----------------------------------------------------------
    def evaluate(self, query_idx: np.ndarray, progress: Callable[[float], None] | None = None) -> pd.DataFrame:
        """Evaluate queries (indices into the FeatureSet) causally. Queries with fewer than
        `min_bank_size` eligible memories are skipped (warm-up)."""
        fs, cfg = self.fs, self.cfg
        query_idx = np.asarray(query_idx)
        query_idx = query_idx[np.argsort(fs.t[query_idx], kind="stable")]
        if not cfg.pool_assets:
            parts = [self._evaluate_group(query_idx[fs.asset[query_idx] == a], a, progress)
                     for a in range(len(fs.assets))]
            return pd.concat(parts).sort_values(["t", "asset"]).reset_index(drop=True) if parts else pd.DataFrame()
        return self._evaluate_group(query_idx, None, progress)

    def _evaluate_group(self, q_idx: np.ndarray, asset: int | None, progress) -> pd.DataFrame:
        fs, cfg = self.fs, self.cfg
        rows: list[dict] = []
        if len(q_idx) == 0:
            return pd.DataFrame(rows)
        B = max(cfg.rebuild_every_bars, 1)
        mult = 1 if cfg.dedupe == "none" else 4
        q_bars = fs.t[q_idx]
        block_starts = np.arange(q_bars.min(), q_bars.max() + 1, B)
        done = 0
        for T0 in block_starts:
            sel = q_idx[(q_bars >= T0) & (q_bars < T0 + B)]
            if len(sel) == 0:
                continue
            pos0 = int(np.searchsorted(self.bank_e, T0, side="right"))
            base = self._bank_slice(0, pos0, asset)
            tree = KDTree(fs.X[base], leaf_size=40) if len(base) else None
            if tree is not None:
                m = min(cfg.k * mult, len(base))
                dist, ind = tree.query(fs.X[sel], k=m)
            for r, qi in enumerate(sel):
                q_bar = int(fs.t[qi])
                pos = int(np.searchsorted(self.bank_e, q_bar, side="right"))
                bank_size = self.eligible_count(q_bar, asset)
                if bank_size < cfg.min_bank_size:
                    continue
                fresh = self._bank_slice(pos0, pos, asset)
                xq = fs.X[qi]
                if tree is not None:
                    c_idx, c_d = base[ind[r]], dist[r]
                    complete = len(c_idx) == len(base)
                    kept = self._merge(c_idx, c_d, fresh, xq, None if complete else c_d[-1])
                    if len(kept) < cfg.k and not complete:   # dedupe starved the prefix: search everything
                        d2, i2 = tree.query(xq[None, :], k=len(base))
                        kept = self._merge(base[i2[0]], d2[0], fresh, xq, None)
                else:
                    kept = self._merge(np.empty(0, int), np.empty(0), fresh, xq, None)
                if self.collect is not None:            # research mode: keep the raw neighbour lists
                    self.collect.append((int(qi), kept))
                d = np.linalg.norm(fs.X[kept] - xq, axis=1)
                st = summarize(d, fs.y[kept], fs.t[kept], cfg)
                rows.append({
                    "fs_index": int(qi), "t": q_bar, "ts": int(fs.ts[q_bar]), "asset": int(fs.asset[qi]),
                    "p_up": st.p_up, "p_down": st.p_down, "dir_score": st.dir_score, "exp_ret": st.exp_ret,
                    "mean_dist": st.mean_dist, "min_dist": st.min_dist, "n": st.n, "n_eff": st.n_eff,
                    "n_eff_cluster": st.n_eff_cluster, "cls": st.cls, "direction": st.direction,
                    "bank_size": bank_size,
                    # audit column: the latest bar any neighbour's label (+embargo) needed. Must be <= t.
                    "max_neighbour_eligible_from": int(self.eligible_from[kept].max()) if len(kept) else -1,
                })
            done += len(sel)
            if progress:
                progress(done / len(q_idx))
        return pd.DataFrame(rows)

    def _merge(self, c_idx: np.ndarray, c_d: np.ndarray, fresh: np.ndarray, xq: np.ndarray,
               cutoff: float | None) -> np.ndarray:
        """Merge tree candidates with fresh memories. When the tree returned only its m nearest,
        the merged list is a true distance-sorted prefix only up to the m-th tree distance, so
        anything beyond `cutoff` is dropped (and the caller widens the search if that starves k)."""
        if len(fresh):
            f_d = np.linalg.norm(self.fs.X[fresh] - xq, axis=1)
            c_idx = np.concatenate([c_idx, fresh]); c_d = np.concatenate([c_d, f_d])
        if cutoff is not None:
            keep = c_d <= cutoff
            c_idx, c_d = c_idx[keep], c_d[keep]
        o = np.lexsort((c_idx, c_d))     # distance, ties broken by index for determinism
        return _dedupe(c_idx[o], self.fs, self.cfg)[: self.cfg.k]
