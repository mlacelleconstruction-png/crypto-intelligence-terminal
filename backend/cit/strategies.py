"""STRATEGY LAB (Phase 1 subset): signal -> candidate generators.

Each strategy turns information available at the close of bar t into candidates. Strategy-level
filters (e.g. edge below costs) are recorded as rejections so every opportunity is accounted for.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config
from .data.store import Panel
from .engines.memory import CLASS_MATCH

STRATEGIES = {
    "memory_match": "Trade MEMORY MATCH signals whose expected 30m return exceeds round-trip costs.",
    "momentum_30m": "BASELINE: long when the trailing 30m return exceeds round-trip costs.",
    "rules": "User rule (Strategy Lab natural language or JSON spec); long-only; trades only if the walk-forward "
             "mean return of earlier signals of the same rule exceeds round-trip costs (unless the cost filter is off).",
    "momentum_engine": "MOMENTUM engine signal ([momentum]); trades only if the walk-forward mean return of "
                       "earlier signals of the same kind exceeds round-trip costs.",
}


def memory_match(mem: pd.DataFrame, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (candidates, strategy_rejections). Opportunity = any MATCH classification."""
    opp = mem[mem["cls"] == CLASS_MATCH].copy()
    hurdle = (cfg.strategy.cost_multiple * cfg.execution.round_trip_cost_bps + cfg.strategy.min_edge_bps) / 1e4
    calibrated = cfg.memory.calibration == "walk_forward" and "exp_ret_cal" in opp
    edge = (opp["exp_ret_cal"] if calibrated else opp["exp_ret"]) * opp["direction"]
    opp["score"] = edge
    warm = edge.isna()
    ok = (edge > hurdle) & ~warm
    cands = opp[ok]
    rej = pd.concat([opp[warm].assign(reasons="calibration_warmup"),
                     opp[~ok & ~warm].assign(reasons="edge_below_costs")])
    if calibrated:
        cands = cands.assign(exp_ret=cands["exp_ret_cal"])
        rej = rej.assign(exp_ret=rej["exp_ret_cal"].fillna(0.0))
    return cands, rej


def momentum_30m(panel: Panel, bars: np.ndarray, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    H = cfg.memory.returns_per_vector
    hurdle = cfg.execution.round_trip_cost_bps / 1e4
    logc = np.log(panel.close)
    rows = []
    for t in bars:
        if t - H < 0:
            continue
        ret = logc[t] - logc[t - H]
        for a in np.nonzero(np.isfinite(ret) & (ret > hurdle))[0]:
            rows.append({"t": int(t), "ts": int(panel.ts[t]), "asset": int(a), "direction": 1,
                         "exp_ret": float(ret[a]), "score": float(ret[a]), "cls": "MOMENTUM"})
    cols = ["t", "ts", "asset", "direction", "exp_ret", "score", "cls"]
    return pd.DataFrame(rows, columns=cols), pd.DataFrame(columns=cols + ["reasons"])


def random_candidates(n: int, t_lo: int, t_hi: int, n_assets: int, allow_short: bool, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    if n <= 0 or t_hi <= t_lo:
        return pd.DataFrame(columns=["t", "asset", "direction", "exp_ret", "score", "cls"])
    t = rng.integers(t_lo, t_hi, n)
    return pd.DataFrame({"t": t, "asset": rng.integers(0, n_assets, n),
                         "direction": rng.choice([-1, 1], n) if allow_short else np.ones(n, int),
                         "exp_ret": 0.0, "score": rng.random(n), "cls": "RANDOM"})


def momentum_engine(panel: Panel, bars: np.ndarray, cfg: Config,
                    feats=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Candidates at `bars` from the configured MOMENTUM signal. Expected return = walk-forward
    mean raw return of all earlier signals (anywhere in the panel) whose label was known."""
    from .engines.momentum import momentum_features, signal_mask, walk_forward_mean
    mo = cfg.momentum
    f = feats or momentum_features(panel, mo.vol_window)
    mask = signal_mask(f, mo.family, mo.param, mo.threshold, mo.gate, mo.sign, mo.gate_level)
    upto = int(np.max(bars)) + 1 if len(bars) else 0
    tt, aa = np.nonzero(mask[:upto])
    cols = ["t", "ts", "asset", "direction", "exp_ret", "score", "cls"]
    if not len(tt):
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=cols + ["reasons"])
    H = mo.horizon_bars
    lc = np.log(panel.close)
    y = np.full(len(tt), np.nan)
    ok = tt + H < len(panel.ts)
    y[ok] = lc[tt[ok] + H, aa[ok]] - lc[tt[ok], aa[ok]]
    est = walk_forward_mean(tt, y, H, mo.min_history)
    sig = f.signal(mo.family, mo.param)[tt, aa]
    df = pd.DataFrame({"t": tt, "ts": panel.ts[tt], "asset": aa, "direction": 1, "exp_ret": est,
                       "score": est, "cls": "MOMENTUM", "signal": sig})
    df = df[np.isin(df["t"], bars)]
    hurdle = (cfg.strategy.cost_multiple * cfg.execution.round_trip_cost_bps + cfg.strategy.min_edge_bps) / 1e4
    warm = df["exp_ret"].isna()
    good = (df["exp_ret"] > hurdle) & ~warm
    rej = pd.concat([df[warm].assign(reasons="estimate_warmup", exp_ret=0.0, score=0.0),
                     df[~good & ~warm].assign(reasons="edge_below_costs")])
    return df[good].reset_index(drop=True), rej.reset_index(drop=True)
