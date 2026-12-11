"""Walk-forward optimisation: tests the OPTIMISER, not a single configuration.

For each fold the optimiser sees only a trailing training window [s - W, s), picks the configuration
with the best training objective (or CASH if none beats zero), and that choice is then traded on the
next test window [s, s + S), which it has never seen. Rolling forward and stitching the test windows
gives an out-of-sample record of the whole procedure: no configuration is ever chosen with
knowledge of the period it is scored on.

Baselines reported per fold, all on the same test windows:
  * cash (0), the fixed base configuration, equal-weight buy-and-hold;
  * random-configuration-per-fold (a distribution: what choosing without information gives);
  * the in-hindsight best configuration per test window (an upper bound, never achievable; the gap
    to it measures how much training-window performance fails to carry over).

Only allowlisted strategy parameters may vary (EVOLVE's allowlist plus the study 008 `rel` family);
costs, sizing, risk and GUARDIAN always come from the base configuration. Deterministic; no LLM.
Each fold's backtests start flat with the configured capital; positions are closed at window ends.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .backtest.metrics import buy_and_hold, compute_metrics
from .config import Config, config_for_replay, deep_merge
from .data.store import Panel
from .evolve import ALLOWED as EVOLVE_ALLOWED
from .evolve import overrides
from .strategies import momentum_engine

ALLOWED = {**EVOLVE_ALLOWED, "momentum.family": lambda v: v in ("trend", "accel", "breakout", "rel")}
SUPPORTED = ("momentum_engine",)


class WfoError(ValueError):
    pass


@dataclass(frozen=True)
class Fold:
    train_start: int
    test_start: int
    test_end: int


def make_folds(lo: int, hi: int, train_bars: int, test_bars: int) -> list[Fold]:
    """Full folds only: training [s - W, s) must start at or after lo, test [s, s + S) end by hi."""
    if train_bars <= 0 or test_bars <= 0:
        raise WfoError("train and test windows must be positive")
    out, s = [], lo + train_bars
    while s + test_bars <= hi:
        out.append(Fold(s - train_bars, s, s + test_bars))
        s += test_bars
    if not out:
        raise WfoError("range too short for one fold")
    return out


def validate_combos(combos: list[dict]) -> None:
    if not combos:
        raise WfoError("no configurations")
    for c in combos:
        for path, v in c.items():
            if path not in ALLOWED:
                raise WfoError(f"walk-forward may not vary '{path}' (not an allowlisted strategy parameter)")
            if not ALLOWED[path](v):
                raise WfoError(f"value {v!r} not allowed for {path}")


def configs(base: dict, combos: list[dict]) -> list[Config]:
    validate_combos(combos)
    cfgs = [config_for_replay(deep_merge(base, overrides(c))) for c in combos]
    for c in cfgs:
        if c.strategy.name not in SUPPORTED:
            raise WfoError(f"walk-forward supports {SUPPORTED}, not {c.strategy.name}")
        ref = cfgs[0]
        if (c.execution, c.risk, c.data) != (ref.execution, ref.risk, ref.data):
            raise WfoError("configurations may differ only in strategy parameters")
    return cfgs


def _net(panel: Panel, cands, rej, cfg: Config, a: int, b: int) -> dict:
    res = run_backtest(panel, cands, cfg, a, b, "wfo", rej)
    m = compute_metrics(res.equity, res.trades, res.decisions, cfg.execution.starting_capital)
    return {"net_pnl": float(m["net_pnl"]), "trades": int(m["total_trades"])}


def walk_forward(panel: Panel, base: dict, combos: list[dict], lo: int, hi: int, train_bars: int,
                 test_bars: int, random_draws: int = 1000, seed: int = 0,
                 progress: Callable[[str], None] = lambda m: None) -> dict:
    cfgs = configs(base, combos)
    base_cfg = config_for_replay(base)
    folds = make_folds(lo, hi, train_bars, test_bars)
    bars = np.arange(lo, hi)
    cache = []
    t0 = time.time()
    for i, cfg in enumerate(cfgs):                         # candidates are causal: computing them once
        cache.append(momentum_engine(panel, bars, cfg))    # over the range equals per-window computation
    base_c = momentum_engine(panel, bars, base_cfg)
    progress(f"candidates for {len(cfgs)} configurations in {time.time() - t0:.0f}s")
    G, F = len(cfgs), len(folds)
    train = np.zeros((F, G)); test = np.zeros((F, G)); test_trades = np.zeros((F, G), int)
    rows = []
    for f, fd in enumerate(folds):
        for g, cfg in enumerate(cfgs):
            cands, rej = cache[g]
            train[f, g] = _net(panel, cands, rej, cfg, fd.train_start, fd.test_start)["net_pnl"]
            r = _net(panel, cands, rej, cfg, fd.test_start, fd.test_end)
            test[f, g], test_trades[f, g] = r["net_pnl"], r["trades"]
        best = int(np.argmax(train[f]))                    # first maximum: grid order breaks ties
        chosen = best if train[f, best] > 0 else None      # nothing made money in training -> CASH
        bt = _net(panel, *base_c, base_cfg, fd.test_start, fd.test_end)
        bh = buy_and_hold(panel, fd.test_start, fd.test_end, base_cfg.execution.starting_capital,
                          base_cfg.execution.fee_bps, base_cfg.execution.half_spread_bps + base_cfg.execution.slippage_bps)
        rows.append({
            "fold": f, "train_from": int(panel.ts[fd.train_start]), "test_from": int(panel.ts[fd.test_start]),
            "test_to": int(panel.ts[fd.test_end - 1]), "chosen": chosen,
            "chosen_config": combos[chosen] if chosen is not None else "CASH",
            "chosen_train_net": float(train[f, best]) if chosen is not None else 0.0,
            "wfo_test_net": float(test[f, chosen]) if chosen is not None else 0.0,
            "wfo_test_trades": int(test_trades[f, chosen]) if chosen is not None else 0,
            "base_test_net": bt["net_pnl"], "base_test_trades": bt["trades"],
            "buy_and_hold_net": float(bh["net_pnl"]),
            "hindsight_best_test_net": float(test[f].max()), "grid_median_test_net": float(np.median(test[f])),
            "configs_profitable_in_train": int((train[f] > 0).sum()),
        })
        progress(f"fold {f + 1}/{F}: {rows[-1]['chosen_config']} -> test {rows[-1]['wfo_test_net']:+.2f}")
    rng = np.random.default_rng(seed)
    rand = test[np.arange(F)[None, :], rng.integers(0, G, (random_draws, F))].sum(axis=1)
    fold_df = pd.DataFrame(rows)
    wfo_total = float(fold_df["wfo_test_net"].sum())
    # train/test rank agreement per fold: does training performance carry over at all?
    rank_corr = [float(pd.Series(train[f]).corr(pd.Series(test[f]), method="spearman"))
                 if np.ptp(train[f]) > 0 and np.ptp(test[f]) > 0 else np.nan for f in range(F)]
    rc = [x for x in rank_corr if np.isfinite(x)]
    return {
        "folds": fold_df, "train_matrix": train, "test_matrix": test,
        "summary": {
            "folds": F, "configs": G, "train_bars": train_bars, "test_bars": test_bars,
            "wfo_total_net": wfo_total, "wfo_trades": int(fold_df["wfo_test_trades"].sum()),
            "folds_in_cash": int((fold_df["chosen"].isna()).sum()),
            "folds_wfo_positive": int((fold_df["wfo_test_net"] > 0).sum()),
            "base_total_net": float(fold_df["base_test_net"].sum()),
            "buy_and_hold_total_net": float(fold_df["buy_and_hold_net"].sum()),
            "hindsight_total_net": float(fold_df["hindsight_best_test_net"].sum()),
            "random_mean": float(rand.mean()), "random_p05": float(np.percentile(rand, 5)),
            "random_p95": float(np.percentile(rand, 95)),
            "wfo_random_percentile": float((rand < wfo_total).mean() * 100),
            "train_test_rank_corr_median": float(np.median(rc)) if rc else None,
        },
    }
