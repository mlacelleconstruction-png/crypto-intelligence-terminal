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
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(p[tr], (y[tr] > 0).astype(float))
        A = np.column_stack([np.ones(len(tr)), e[tr]])
        (a, b), *_ = np.linalg.lstsq(A, y[tr], rcond=None)
        p_cal[blk] = iso.predict(p[blk])
        e_cal[blk] = a + b * e[blk]
        slope[blk] = b
        audit[blk] = int(eligible_from[tr].max())
    return out.assign(p_up_cal=p_cal, exp_ret_cal=e_cal, cal_slope=slope, cal_max_label_eligible=audit)


def brier(p: np.ndarray, y: np.ndarray) -> float | None:
    ok = np.isfinite(p) & np.isfinite(y)
    if not ok.any():
        return None
    return float(np.mean((p[ok] - (y[ok] > 0)) ** 2))
