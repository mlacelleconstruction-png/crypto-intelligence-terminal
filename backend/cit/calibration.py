"""Walk-forward calibration of MEMORY outputs.

Every `refit_every` bars the calibrators are refit using ONLY earlier queries whose realised label
was already known at the block start (eligible_from <= block start). They are then applied to the
queries inside the block. This is causal: a decision at bar t never depends on a label that became
known after t. Rows in blocks with too little history get NaN (no calibrated view => no trade).

    p_up_cal   = isotonic( raw weighted P(up) -> 1[y > 0] )
    exp_ret_cal = a + b * raw E[r]            (least squares; b < 1 means shrinkage)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression


class Calibrator:
    """Isotonic P(up) + linear E[r] shrinkage, fit on rows whose labels are already known."""

    def __init__(self, p: np.ndarray, e: np.ndarray, y: np.ndarray):
        self.iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(p, (y > 0).astype(float))
        A = np.column_stack([np.ones(len(e)), e])
        (self.a, self.b), *_ = np.linalg.lstsq(A, y, rcond=None)
        self.n = len(y)

    def apply(self, p: np.ndarray, e: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self.iso.predict(p), self.a + self.b * e


def training_rows(eligible_from: np.ndarray, y: np.ndarray, T0: int) -> np.ndarray:
    """Indices of rows whose label was known (eligible) at bar T0."""
    return np.nonzero((eligible_from <= T0) & np.isfinite(y))[0]


def walk_forward_calibrate(mem: pd.DataFrame, y: np.ndarray, eligible_from: np.ndarray,
                           refit_every: int = 288, min_samples: int = 2000) -> pd.DataFrame:
    """mem rows need columns t, p_up, exp_ret. y / eligible_from are aligned with mem rows."""
    out = mem.copy()
    n = len(out)
    p_cal = np.full(n, np.nan); e_cal = np.full(n, np.nan); slope = np.full(n, np.nan)
    audit = np.full(n, -1, dtype=np.int64)
    if n == 0:
        return out.assign(p_up_cal=p_cal, exp_ret_cal=e_cal, cal_slope=slope, cal_max_label_eligible=audit)
    t = out["t"].to_numpy(); p = out["p_up"].to_numpy(); e = out["exp_ret"].to_numpy()
    known = np.isfinite(y)
    order = np.argsort(eligible_from, kind="stable")
    ef_sorted = eligible_from[order]
    for T0 in range(int(t.min()), int(t.max()) + 1, refit_every):
        blk = np.nonzero((t >= T0) & (t < T0 + refit_every))[0]
        if not len(blk):
            continue
        tr = order[: np.searchsorted(ef_sorted, T0, side="right")]
        tr = tr[known[tr]]
        if len(tr) < min_samples:
            continue
        cal = Calibrator(p[tr], e[tr], y[tr])
        p_cal[blk], e_cal[blk] = cal.apply(p[blk], e[blk])
        slope[blk] = cal.b
        audit[blk] = int(eligible_from[tr].max())
    return out.assign(p_up_cal=p_cal, exp_ret_cal=e_cal, cal_slope=slope, cal_max_label_eligible=audit)


def brier(p: np.ndarray, y: np.ndarray) -> float | None:
    ok = np.isfinite(p) & np.isfinite(y)
    if not ok.any():
        return None
    return float(np.mean((p[ok] - (y[ok] > 0)) ** 2))
