"""End-to-end reproducible research run: data -> features -> MEMORY -> strategy -> GUARDIAN ->
backtest -> baselines -> signal quality -> saved run folder."""
from __future__ import annotations

import dataclasses
import json
import subprocess
import time
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from . import __version__
from . import events
from .backtest.engine import run_backtest
from .backtest.metrics import buy_and_hold, compute_metrics, drawdown
from .calibration import walk_forward_calibrate
from .config import ROOT, Config, load_config
from .data.store import KIND_SYNTHETIC, Panel, load_manifest, load_panel
from .data.synthetic import synthetic_panel
from .engines.memory import MemoryEngine
from .evaluation import cross_sectional_mean, signal_quality
from .features import build_features
from .splits import make_splits, record_test_unseal, splits_dict
from .strategies import memory_match, momentum_30m, momentum_engine, random_candidates

RUNS_DIR = ROOT / "runs"


class LeakageError(AssertionError):
    pass


def split_embargo(cfg: Config) -> int:
    if cfg.strategy.name == "rules":                           # rule lookback + holding horizon
        from .rules import lookback, parse_spec
        return max(cfg.splits.embargo_bars, lookback(parse_spec(cfg.strategy.rules)) + cfg.strategy.hold_bars)
    if cfg.strategy.name == "momentum_engine":                 # study 004: longest lookback + horizon
        mo = cfg.momentum                                       # study 008: long lookbacks need more
        from .engines.momentum import lookback_bars
        long_lb = (max(lookback_bars(mo.family, mo.param), mo.vol_window) + mo.horizon_bars
                   if mo.param > mo.vol_window or mo.horizon_bars > 24 else 0)   # study 004 range: unchanged
        return max(cfg.splits.embargo_bars, mo.vol_window + 24, mo.horizon_bars, long_lb)
    """Gap between splits must cover the label horizon plus the pattern window."""
    return max(cfg.splits.embargo_bars, cfg.memory.horizon_bars + cfg.memory.returns_per_vector)


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _downsample(ts: np.ndarray, eq: np.ndarray, max_pts: int = 2500) -> list[list]:
    step = max(1, len(eq) // max_pts)
    idx = np.unique(np.concatenate([np.arange(0, len(eq), step), [len(eq) - 1]])) if len(eq) else []
    dd = drawdown(eq)
    return [[int(ts[i]), round(float(eq[i]), 4), round(float(dd[i]) * 100, 4)] for i in idx]


def get_panel(cfg: Config, synthetic: bool) -> Panel:
    if synthetic:
        return synthetic_panel(cfg.data.assets, cfg.data.days * 288, seed=7, planted_edge=0.0)
    return load_panel(cfg)


def _momentum_quality(panel: Panel, cands: pd.DataFrame, srej: pd.DataFrame, cfg: Config,
                      market_move: np.ndarray) -> dict:
    """Evaluation only: thinned excess / raw stats of ALL momentum signals in the split."""
    from .evaluation import thinned_long_stats
    sig = pd.concat([cands, srej[srej.columns.intersection(cands.columns)]]) if len(srej) else cands
    if not len(sig):
        return {"signals": 0}
    H = cfg.momentum.horizon_bars
    t = sig["t"].to_numpy().astype(int); a = sig["asset"].to_numpy().astype(int)
    lc = np.log(panel.close)
    y = np.full(len(t), np.nan)
    ok = t + H < len(panel.ts)
    y[ok] = lc[t[ok] + H, a[ok]] - lc[t[ok], a[ok]]
    df = pd.DataFrame({"t": t, "asset": a, "direction": 1, "y": y, "excess": y - market_move[t]})
    return {"signals": int(len(df)), "thinned_raw": thinned_long_stats(df, H, "y"),
            "thinned_excess": thinned_long_stats(df, H, "excess")}


def run_pipeline(cfg_overrides: dict | None = None, config_path: str | None = None, synthetic: bool = False,
                 unseal_test: bool = False, note: str = "", cfg: Config | None = None, panel: Panel | None = None,
                 progress: Callable[[float, str], None] | None = None, runs_dir: Path | None = None) -> dict:
    t0 = time.time()
    prog = progress or (lambda f, m: None)
    cfg = cfg or load_config(config_path, cfg_overrides)
    runs_dir = runs_dir or RUNS_DIR
    run_id = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + f"-{cfg.hash()}"
    events.emit("STRATEGY_LAB", "run_started", f"Backtest {run_id} started", run_id=run_id,
                strategy=cfg.strategy.name, synthetic=synthetic)

    prog(0.02, "loading data")
    panel = panel or get_panel(cfg, synthetic)
    events.emit("RADAR", "data_loaded", f"{panel.kind} data: {len(panel.assets)} assets x {len(panel.ts)} bars",
                run_id=run_id, data_kind=panel.kind)

    prog(0.05, "building features")
    fs = build_features(panel, cfg.memory)
    min_start = cfg.memory.vol_window + cfg.memory.returns_per_vector + 1
    if cfg.memory.feature_set == "returns6+context":
        min_start = 7 * cfg.memory.vol_window + 1          # context z-scores need a longer trailing window
    use_memory = cfg.strategy.name not in ("momentum_engine", "rules")
    if cfg.strategy.name == "momentum_engine":
        min_start = max(min_start, 2 * cfg.momentum.vol_window + 7, cfg.momentum.param + cfg.momentum.vol_window + 7)
    if cfg.strategy.name == "rules":
        from .rules import lookback, needs, parse_spec
        spec = parse_spec(cfg.strategy.rules)
        use_memory = "memory" in needs(spec)
        min_start = max(min_start, lookback(spec) + 7)
    split_cfg = dataclasses.replace(cfg.splits, embargo_bars=split_embargo(cfg))
    splits = make_splits(len(panel.ts), split_cfg, min_start=min_start)
    active = ["dev", "val"] + (["test"] if unseal_test else [])
    in_scope = np.zeros(len(fs), bool)
    for name in active:
        s = splits[name]
        in_scope |= (fs.t >= s.start) & (fs.t < s.end)
    query_idx = np.nonzero(in_scope)[0] if use_memory else np.array([], dtype=int)

    prog(0.08, f"MEMORY: evaluating {len(query_idx)} queries")
    engine = MemoryEngine(fs, cfg.memory)
    tm = time.time()
    mem = engine.evaluate(query_idx, progress=lambda f: prog(0.08 + 0.6 * f, "MEMORY walk-forward search")) \
        if len(query_idx) else pd.DataFrame(columns=["t", "fs_index", "asset", "cls", "max_neighbour_eligible_from"])
    mem_secs = time.time() - tm
    violations = int((mem["max_neighbour_eligible_from"] > mem["t"]).sum()) if len(mem) else 0
    if violations:
        raise LeakageError(f"{violations} queries used memories whose label was not yet known")
    events.emit("MEMORY", "evaluated", f"{len(mem)} pattern queries classified in {mem_secs:.1f}s",
                run_id=run_id, counts=mem["cls"].value_counts().to_dict() if len(mem) else {})
    events.emit("GUARDIAN", "leakage_audit", "Leakage audit passed: 0 neighbours with unknown labels",
                run_id=run_id, checked=int(len(mem)))
    y_real = fs.y[mem["fs_index"].to_numpy()] if len(mem) else np.array([])
    market_move = cross_sectional_mean(panel.close, cfg.memory.horizon_bars)   # evaluation only
    market_move_m = cross_sectional_mean(panel.close, cfg.momentum.horizon_bars)
    if cfg.memory.calibration == "walk_forward" and len(mem):
        prog(0.69, "walk-forward calibration")
        elig = fs.label_ready[mem["fs_index"].to_numpy()] + cfg.memory.embargo_bars
        mem = walk_forward_calibrate(mem, y_real, elig, refit_every=cfg.memory.rebuild_every_bars,
                                     min_samples=cfg.memory.calibration_min_samples)
        bad = int(((mem["cal_max_label_eligible"] > mem["t"]) & (mem["cal_max_label_eligible"] >= 0)).sum())
        if bad:
            raise LeakageError(f"{bad} calibrated queries used labels not yet known")
        violations += bad
        events.emit("MEMORY", "calibrated", "Walk-forward calibration applied (causal refit every block)",
                    run_id=run_id, calibrated_rows=int(np.isfinite(mem["exp_ret_cal"]).sum()))

    results, equity_out, all_trades, all_decisions = {}, {}, [], []
    mfeats = None
    for i, name in enumerate(active):
        s = splits[name]
        xmask = None                                         # rule exits (rules strategy only)
        prog(0.7 + 0.25 * i / len(active), f"backtesting {name}")
        in_s = (mem["t"] >= s.start) & (mem["t"] < s.end) if len(mem) else pd.Series(dtype=bool)
        ms = mem[in_s] if len(mem) else mem
        if cfg.strategy.name == "memory_match":
            cands, srej = memory_match(ms, cfg) if len(ms) else (ms, ms)
        elif cfg.strategy.name == "momentum_engine":
            if mfeats is None:
                from .engines.momentum import features_for
                mfeats = features_for(panel, cfg.momentum)
            cands, srej = momentum_engine(panel, np.arange(s.start, s.end), cfg, mfeats)
        elif cfg.strategy.name == "rules":
            from .rules import exit_mask, rules_strategy
            cands, srej = rules_strategy(panel, np.arange(s.start, s.end), cfg, mem if len(mem) else None)
            xmask = exit_mask(panel, spec, mem if len(mem) else None)
        elif cfg.strategy.name == "momentum_30m":
            cands, srej = momentum_30m(panel, np.arange(s.start, s.end), cfg)
        else:
            raise ValueError(f"unknown strategy {cfg.strategy.name}")
        res = run_backtest(panel, cands, cfg, s.start, s.end, name, srej, exit_mask=xmask)
        met = compute_metrics(res.equity, res.trades, res.decisions, cfg.execution.starting_capital)

        bh = buy_and_hold(panel, s.start, s.end, cfg.execution.starting_capital, cfg.execution.fee_bps,
                          cfg.execution.half_spread_bps + cfg.execution.slippage_bps)
        baselines = {"buy_and_hold_equal_weight": {k: v for k, v in bh.items() if k != "equity"}}
        if cfg.strategy.name != "momentum_30m":
            mc, _ = momentum_30m(panel, np.arange(s.start, s.end), cfg)
            mr = run_backtest(panel, mc, cfg, s.start, s.end, name + "_momentum")
            baselines["momentum_30m"] = {kk: compute_metrics(mr.equity, mr.trades, mr.decisions,
                                                            cfg.execution.starting_capital)[kk]
                                         for kk in ("net_pnl", "return_pct", "total_trades", "win_rate_pct",
                                                    "max_drawdown_pct", "profit_factor")}
        # Random-timing baseline: same number of ENTRY ATTEMPTS as trades the strategy actually took,
        # same direction policy, same exits, costs and GUARDIAN. Answers "is the timing better than luck?"
        n_c = int(met["accepted"])
        rnd = []
        for seed in range(cfg.baselines.random_seeds if n_c else 0):
            rc = random_candidates(n_c, s.start, s.end - 1, len(panel.assets), cfg.strategy.allow_short, seed)
            rr = run_backtest(panel, rc, cfg, s.start, s.end, f"{name}_rand{seed}", exit_mask=xmask)   # same exits
            rnd.append(float(rr.equity[-1] - cfg.execution.starting_capital))
        if rnd:
            arr = np.array(rnd)
            baselines["random_timing"] = {
                "seeds": len(arr), "candidates_per_seed": n_c, "mean_net_pnl": round(float(arr.mean()), 4),
                "std_net_pnl": round(float(arr.std(ddof=1)), 4) if len(arr) > 1 else None,
                "p05": round(float(np.percentile(arr, 5)), 4), "p95": round(float(np.percentile(arr, 95)), 4),
                "strategy_percentile": round(float((arr < met["net_pnl"]).mean() * 100), 1),
            }
        mkt = market_move[ms["t"].to_numpy()] if len(ms) else None
        quality = signal_quality(ms, y_real[in_s.to_numpy()] if len(mem) else np.array([]),
                                 cfg.memory.horizon_bars, mkt)
        results[name] = {"split": splits_dict({name: s})[name], "metrics": met, "baselines": baselines,
                         "signal_quality": quality, "memory_queries": int(len(ms))}
        if cfg.strategy.name == "momentum_engine":
            results[name]["momentum_signal_quality"] = _momentum_quality(panel, cands, srej, cfg, market_move_m)
        equity_out[name] = {"strategy": _downsample(res.ts, res.equity),
                            "buy_and_hold": _downsample(res.ts, bh["equity"])}
        if len(res.trades):
            all_trades.append(res.trades.assign(split=name))
        if len(res.decisions):
            all_decisions.append(res.decisions.assign(split=name))
        events.emit("STRATEGY_LAB", "split_done",
                    f"{name}: {met['total_trades']} trades, net {met['net_pnl']:+.2f}", run_id=run_id, split=name,
                    accepted=met["accepted"], rejected=met["rejected"])
        if met["rejected"]:
            events.emit("GUARDIAN", "vetoes", f"{name}: {met['rejected']} opportunities rejected",
                        run_id=run_id, reasons=met["rejection_reasons"])

    seal = None
    if unseal_test:
        seal = record_test_unseal(runs_dir / "test_seal.json", run_id, cfg.hash(), panel.fingerprint())
        events.emit("GUARDIAN", "test_unsealed", "Sealed test period evaluated", run_id=run_id, **seal)

    manifest = None if panel.kind == KIND_SYNTHETIC else load_manifest(cfg)
    primary = "test" if unseal_test else "val"
    pm = results[primary]["metrics"]
    summary = {
        "run_id": run_id, "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "kind": panel.kind, "note": note, "code_version": __version__, "git_commit": _git_commit(),
        "data": {"source": panel.source, "assets": panel.assets, "bars": int(len(panel.ts)),
                 "start_ts": int(panel.ts[0]), "end_ts": int(panel.ts[-1]), "fingerprint": panel.fingerprint(),
                 "fetched_at_utc": manifest.get("fetched_at_utc") if manifest else None},
        "config": cfg.to_dict(), "config_hash": cfg.hash(), "splits": splits_dict(splits),
        "test_unsealed": unseal_test, "test_seal": seal,
        "leakage_audit": {"queries_checked": int(len(mem)), "violations": violations},
        "memory": {"queries": int(len(mem)), "seconds": round(mem_secs, 2),
                   "class_counts": mem["cls"].value_counts().to_dict() if len(mem) else {}},
        "results": results,
        "headline": {"kind": panel.kind, "primary_split": primary, "strategy": cfg.strategy.name,
                     "net_pnl": pm["net_pnl"], "return_pct": pm["return_pct"], "trades": pm["total_trades"],
                     "win_rate_pct": pm["win_rate_pct"], "max_drawdown_pct": pm["max_drawdown_pct"],
                     "profit_factor": pm["profit_factor"], "opportunities": pm["opportunities"],
                     "rejected": pm["rejected"]},
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    out = runs_dir / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (out / "equity.json").write_text(json.dumps(equity_out))
    trades = pd.concat(all_trades) if all_trades else pd.DataFrame()
    trades.to_csv(out / "trades.csv", index=False)
    decisions = pd.concat(all_decisions) if all_decisions else pd.DataFrame()
    decisions.to_parquet(out / "decisions.parquet", index=False)
    if len(mem):
        m2 = mem.copy()
        m2["asset"] = [panel.assets[a] for a in m2["asset"]]
        m2["realized_forward_return"] = y_real           # evaluation only; joined after the fact
        m2.to_parquet(out / "memory_signals.parquet", index=False)
    prog(1.0, "done")
    events.emit("STRATEGY_LAB", "run_finished", f"Backtest {run_id} finished in {summary['elapsed_seconds']}s",
                run_id=run_id, headline=summary["headline"])
    return summary
