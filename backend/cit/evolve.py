"""EVOLVE — performance analysis and validated improvement proposals (reports/evolve_protocol.md).

    python -m cit.evolve analyze <run_id|paper>   diagnose a backtest run or the paper ledger
    python -m cit.evolve register-cycle1          pre-register cycle 1 (memory_match exits/thresholds)
    python -m cit.evolve search <cycle>           development split only
    python -m cit.evolve screen <cycle>           one validation look (alpha-spending ledger)
    python -m cit.evolve forward <cycle>          forward validation on bars newer than the proposal
    python -m cit.evolve status                   all cycles

EVOLVE proposes; it never deploys. It writes only under reports/evolve/ and runs/. Deterministic: no LLM.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import time
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from scipy.stats import norm

from . import events
from .backtest.engine import run_backtest
from .backtest.metrics import compute_metrics
from .calibration import walk_forward_calibrate
from .config import ROOT, Config, config_for_replay, deep_merge, load_config
from .data.store import Panel
from .engines.memory import MemoryEngine
from .features import build_features
from .splits import make_splits
from .strategies import memory_match, momentum_engine

EVOLVE_DIR = ROOT / "reports" / "evolve"
PROTOCOL = "reports/evolve_protocol.md"

# Parameters a cycle may vary. Risk, GUARDIAN, execution costs, leverage, shorting and data are
# deliberately absent: EVOLVE may never loosen a safety limit or a cost assumption.
ALLOWED = {
    "strategy.cost_multiple": lambda v: float(v) >= 1.0,
    "strategy.min_edge_bps": lambda v: float(v) >= 0.0,
    "strategy.hold_bars": lambda v: 1 <= int(v) <= 288,
    "strategy.stop_loss_bps": lambda v: float(v) > 0,
    "strategy.take_profit_bps": lambda v: float(v) > 0,
    "memory.calibration": lambda v: v in ("none", "walk_forward"),
    "momentum.family": lambda v: v in ("trend", "accel", "breakout"),
    "momentum.param": lambda v: int(v) > 0,
    "momentum.threshold": lambda v: float(v) > 0,
    "momentum.gate": lambda v: v in ("none", "volume", "volatility"),
    "momentum.gate_level": lambda v: float(v) > 0,
    "momentum.sign": lambda v: int(v) in (-1, 1),
    "momentum.horizon_bars": lambda v: 1 <= int(v) <= 288,
}
GATES = {
    "search": {"min_trades": 30, "min_net_pnl": 0.0, "objective": "per-trade net return t-statistic"},
    "screen": {"min_trades": 20, "alpha_total": 0.05, "alpha_k": "0.05*6/(pi^2*k^2)", "min_random_pct": 95.0,
               "beat_incumbent": True, "reproduce_rel_tol": 1e-6},
    "forward": {"min_days": 14, "min_trades": 30, "z": 1.645, "beat_incumbent": True},
}


class EvolveError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- helpers
def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str))
    tmp.replace(path)


def _read(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


def validate_space(space: dict[str, list]) -> None:
    if not space:
        raise EvolveError("empty search space")
    for path, values in space.items():
        if path not in ALLOWED:
            raise EvolveError(f"EVOLVE may not vary '{path}' (not an allowlisted strategy parameter)")
        if not values:
            raise EvolveError(f"no values for {path}")
        for v in values:
            if not ALLOWED[path](v):
                raise EvolveError(f"value {v!r} not allowed for {path}")


def overrides(combo: dict) -> dict:
    out: dict = {}
    for path, v in combo.items():
        sec, key = path.split(".")
        out.setdefault(sec, {})[key] = v
    return out


def grid(space: dict[str, list]) -> list[dict]:
    keys = sorted(space)
    return [dict(zip(keys, vals)) for vals in itertools.product(*(space[k] for k in keys))]


def apply(base: dict, combo: dict) -> Config:
    return config_for_replay(deep_merge(base, overrides(combo)))


def trade_stats(trades: pd.DataFrame) -> dict:
    """Per-trade net return in bp on notional: n, mean, t = mean / (sd / sqrt(n))."""
    if trades is None or not len(trades):
        return {"n": 0, "mean_bps": None, "t": None}
    r = (trades["net_pnl"] / trades["notional"]).to_numpy() * 1e4
    sd = r.std(ddof=1) if len(r) > 1 else np.nan
    t = float(r.mean() / (sd / math.sqrt(len(r)))) if len(r) > 1 and sd > 0 else None
    return {"n": int(len(r)), "mean_bps": float(r.mean()), "t": t}


def alpha_k(k: int, total: float = 0.05) -> float:
    """Alpha for the k-th validation look ever (1-based). Sums to `total` over k = 1..inf."""
    return total * 6 / (math.pi ** 2 * k * k)


def z_k(k: int) -> float:
    return float(norm.ppf(1 - alpha_k(k)))


# ----------------------------------------------------------------------------- signals + backtest
def _min_start(cfg: Config) -> int:
    m = cfg.memory.vol_window + cfg.memory.returns_per_vector + 1
    if cfg.memory.feature_set == "returns6+context":
        m = 7 * cfg.memory.vol_window + 1
    if cfg.strategy.name == "momentum_engine":
        m = max(m, 2 * cfg.momentum.vol_window + 7)
    return m


def memory_table(panel: Panel, cfg: Config, t_lo: int, t_hi: int) -> pd.DataFrame:
    """MEMORY signals for bars [t_lo, t_hi) with walk-forward calibration, exactly as the pipeline
    computes them (causal; the leakage audits are re-checked here)."""
    fs = build_features(panel, cfg.memory)
    q = np.nonzero((fs.t >= t_lo) & (fs.t < t_hi))[0]
    mem = MemoryEngine(fs, cfg.memory).evaluate(q)
    if not len(mem):
        return mem
    if int((mem["max_neighbour_eligible_from"] > mem["t"]).sum()):
        raise EvolveError("MEMORY leakage audit failed")
    y = fs.y[mem["fs_index"].to_numpy()]
    elig = fs.label_ready[mem["fs_index"].to_numpy()] + cfg.memory.embargo_bars
    mem = walk_forward_calibrate(mem, y, elig, refit_every=cfg.memory.rebuild_every_bars,
                                 min_samples=cfg.memory.calibration_min_samples)
    if int(((mem["cal_max_label_eligible"] > mem["t"]) & (mem["cal_max_label_eligible"] >= 0)).sum()):
        raise EvolveError("calibration leakage audit failed")
    return mem


def simulate(cfg: Config, panel: Panel, mem: pd.DataFrame | None, start: int, end: int, label: str):
    """Candidates for `cfg` and a PortfolioSim backtest over [start, end). Returns (result, metrics)."""
    if cfg.strategy.name == "memory_match":
        ms = mem[(mem["t"] >= start) & (mem["t"] < end)] if mem is not None and len(mem) else pd.DataFrame()
        if len(ms) and cfg.memory.calibration != "walk_forward":
            ms = ms.drop(columns=["exp_ret_cal", "p_up_cal"], errors="ignore")
        cands, rej = memory_match(ms, cfg) if len(ms) else (ms, ms)
    elif cfg.strategy.name == "momentum_engine":
        cands, rej = momentum_engine(panel, np.arange(start, end), cfg)
    else:
        raise EvolveError(f"EVOLVE does not support strategy {cfg.strategy.name}")
    res = run_backtest(panel, cands, cfg, start, end, label, rej)
    return res, compute_metrics(res.equity, res.trades, res.decisions, cfg.execution.starting_capital)


# ----------------------------------------------------------------------------- cycle stages
def register(name: str, space: dict[str, list], base: Config, panel: Panel, root: Path | None = None,
             note: str = "") -> str:
    validate_space(space)
    if base.strategy.name == "memory_match" and any(p.startswith("momentum.") for p in space):
        raise EvolveError("momentum.* parameters do nothing for memory_match")
    root = root or EVOLVE_DIR
    cycle = f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{name}"
    reg = {"cycle": cycle, "name": name, "note": note, "protocol": PROTOCOL,
           "registered_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "registered_ms": int(time.time() * 1000),
           "space": space, "n_configs": len(grid(space)), "gates": GATES,
           "incumbent": base.to_dict(), "incumbent_hash": base.hash(),
           "data": {"kind": panel.kind, "fingerprint": panel.fingerprint(), "bars": int(len(panel.ts)),
                    "start_ts": int(panel.ts[0]), "end_ts": int(panel.ts[-1])}}
    from .pipeline import _git_commit
    reg["git_commit"] = _git_commit()
    reg["hash"] = _hash(reg)
    d = root / cycle
    if d.exists():
        raise EvolveError(f"cycle {cycle} already exists")
    _write(d / "registration.json", reg)
    events.emit("EVOLVE", "cycle_registered", f"EVOLVE cycle {cycle}: {reg['n_configs']} configurations registered",
                cycle=cycle, hash=reg["hash"])
    return cycle


def _load_reg(d: Path, panel: Panel | None = None) -> dict:
    reg = _read(d / "registration.json")
    if reg is None:
        raise EvolveError(f"no registration in {d}")
    h = reg.pop("hash")
    if _hash(reg) != h:
        raise EvolveError("registration was modified after it was written")
    reg["hash"] = h
    if panel is not None and panel.fingerprint() != reg["data"]["fingerprint"]:
        raise EvolveError("dataset differs from the one registered")
    return reg


def search(d: Path, panel: Panel, progress: Callable[[str], None] = print) -> dict:
    reg = _load_reg(d, panel)
    if (d / "search.json").exists():
        raise EvolveError("search already ran for this cycle; register a new cycle instead")
    base = reg["incumbent"]
    combos = grid(reg["space"])
    cfg0 = apply(base, combos[0])
    dev = make_splits(len(panel.ts), cfg0.splits, min_start=_min_start(cfg0))["dev"]
    t0 = time.time()
    mem = None
    if cfg0.strategy.name == "memory_match":
        progress(f"MEMORY on dev bars [{dev.start}, {dev.end}) …")
        mem = memory_table(panel, cfg0, dev.start, dev.end)
    rows = []
    for i, combo in enumerate(combos):
        cfg = apply(base, combo)
        s = make_splits(len(panel.ts), cfg.splits, min_start=_min_start(cfg))["dev"]
        if (s.start, s.end) != (dev.start, dev.end):
            raise EvolveError("configurations in one cycle must share the dev split")
        res, met = simulate(cfg, panel, mem, s.start, s.end, "dev")
        st = trade_stats(res.trades)
        rows.append({"i": i, **combo, "config_hash": cfg.hash(), "trades": st["n"], "net_pnl": met["net_pnl"],
                     "mean_bps": st["mean_bps"], "t": st["t"], "gross_pnl": met["gross_pnl_before_costs"],
                     "costs": met["total_costs"], "win_rate_pct": met["win_rate_pct"],
                     "max_drawdown_pct": met["max_drawdown_pct"]})
        if (i + 1) % 25 == 0:
            progress(f"{i + 1}/{len(combos)} configurations")
    df = pd.DataFrame(rows)
    df.to_csv(d / "dev_results.csv", index=False)
    g = GATES["search"]
    elig = df[(df["trades"] >= g["min_trades"]) & (df["net_pnl"] > g["min_net_pnl"]) & df["t"].notna()]
    out = {"cycle": reg["cycle"], "configs": len(df), "eligible": int(len(elig)), "dev_split": [dev.start, dev.end],
           "seconds": round(time.time() - t0, 1),
           "max_dev_trades": int(df["trades"].max()), "best_dev_net_pnl": float(df["net_pnl"].max()),
           "configs_with_trades": int((df["trades"] > 0).sum())}
    if len(elig):
        best = elig.sort_values(["t", "i"], ascending=[False, True]).iloc[0]
        combo = {k: _py(best[k]) for k in reg["space"]}
        out.update({"verdict": "CANDIDATE", "candidate": combo, "candidate_hash": apply(base, combo).hash(),
                    "dev": {"trades": int(best["trades"]), "net_pnl": float(best["net_pnl"]),
                            "mean_bps": float(best["mean_bps"]), "t": float(best["t"])}})
    else:
        out["verdict"] = "NO_CANDIDATE"
        out["reason"] = (f"no configuration had >= {g['min_trades']} dev trades and positive dev net P&L; "
                         "validation not touched")
    _write(d / "search.json", out)
    events.emit("EVOLVE", "search_done", f"EVOLVE {reg['cycle']}: {out['verdict']} ({len(df)} configs on dev)",
                cycle=reg["cycle"], verdict=out["verdict"])
    return out


def _py(v):
    return v.item() if hasattr(v, "item") else v


def _ledger(root: Path) -> dict:
    return _read(root / "ledger.json") or {"screens": []}


def screen(d: Path, panel: Panel, root: Path | None = None, runs_dir: Path | None = None) -> dict:
    """One validation look, by an independent recomputation (the full backtest pipeline)."""
    from .pipeline import run_pipeline
    root = root or d.parent
    reg = _load_reg(d, panel)
    srch = _read(d / "search.json")
    if srch is None:
        raise EvolveError("run search first")
    if srch["verdict"] != "CANDIDATE":
        raise EvolveError(f"search ended {srch['verdict']}; there is nothing to screen")
    if (d / "screen.json").exists():
        raise EvolveError("this cycle's single validation look was already used")
    led = _ledger(root)
    k = len(led["screens"]) + 1
    led["screens"].append({"k": k, "cycle": reg["cycle"], "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "candidate_hash": srch["candidate_hash"]})
    _write(root / "ledger.json", led)                     # the look is counted before anything is computed
    runs_dir = runs_dir or (d / "runs")
    out = {"cycle": reg["cycle"], "k": k, "alpha": alpha_k(k), "z_required": z_k(k)}
    stats = {}
    for who, cfg in (("candidate", apply(reg["incumbent"], srch["candidate"])),
                     ("incumbent", config_for_replay(reg["incumbent"]))):
        s = run_pipeline(cfg=cfg, panel=panel, runs_dir=runs_dir, note=f"EVOLVE {reg['cycle']} screen: {who}")
        tr = pd.read_csv(runs_dir / s["run_id"] / "trades.csv") if (runs_dir / s["run_id"] / "trades.csv").stat().st_size > 2 \
            else pd.DataFrame()
        val_tr = tr[tr["split"] == "val"] if len(tr) else tr
        r = s["results"]
        stats[who] = {"run_id": s["run_id"], "dev_net_pnl": r["dev"]["metrics"]["net_pnl"],
                      "val_net_pnl": r["val"]["metrics"]["net_pnl"], "val": trade_stats(val_tr),
                      "random_pct": (r["val"]["baselines"].get("random_timing") or {}).get("strategy_percentile")}
    c, inc = stats["candidate"], stats["incumbent"]
    g = GATES["screen"]
    dev_ref = srch["dev"]["net_pnl"]
    reproduced = abs(c["dev_net_pnl"] - dev_ref) <= g["reproduce_rel_tol"] * max(1.0, abs(dev_ref))
    gates = {"R0_reproduced": reproduced,
             "S1_trades": c["val"]["n"] >= g["min_trades"],
             "S2_positive_and_beats_incumbent": c["val_net_pnl"] > 0 and c["val_net_pnl"] > inc["val_net_pnl"],
             "S3_t": c["val"]["t"] is not None and c["val"]["t"] >= out["z_required"],
             "S4_random_timing": (c["random_pct"] or 0) >= g["min_random_pct"]}
    verdict = "INCONSISTENT" if not reproduced else ("PENDING_FORWARD" if all(gates.values()) else "SCREEN_FAILED")
    out.update({"stats": stats, "gates": gates, "verdict": verdict,
                "screened_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if verdict == "PENDING_FORWARD":
        out["forward_t0_ms"] = int(time.time() * 1000)
    _write(d / "screen.json", out)
    led["screens"][-1]["verdict"] = verdict
    _write(root / "ledger.json", led)
    events.emit("EVOLVE", "screen_done", f"EVOLVE {reg['cycle']}: {verdict}", cycle=reg["cycle"], k=k)
    return out


def forward_status(d: Path, now_ms: int | None = None) -> dict:
    scr = _read(d / "screen.json")
    if not scr or scr.get("verdict") != "PENDING_FORWARD":
        return {"state": "not_applicable"}
    if (d / "forward.json").exists():
        return {"state": "done", **_read(d / "forward.json")}
    now_ms = now_ms or int(time.time() * 1000)
    days = (now_ms - scr["forward_t0_ms"]) / 86_400_000
    need = GATES["forward"]["min_days"]
    return {"state": "collecting", "elapsed_days": round(days, 2), "required_days": need,
            "ready": days >= need, "note": "No forward statistics are computed before the window closes."}


def forward(d: Path, fetch: Callable[[str, int, int], pd.DataFrame], now_ms: int | None = None) -> dict:
    """The single forward look: bars that opened after the proposal was frozen (T0)."""
    from .data.sources import INTERVAL_MS
    from .data.store import build_panel
    reg = _load_reg(d)
    st = forward_status(d, now_ms)
    if st["state"] != "collecting":
        raise EvolveError(f"forward validation not applicable ({st['state']})")
    if not st["ready"]:
        raise EvolveError(f"forward window still open: {st['elapsed_days']} of {st['required_days']} days")
    scr = _read(d / "screen.json")
    srch = _read(d / "search.json")
    t0 = scr["forward_t0_ms"]
    now_ms = now_ms or int(time.time() * 1000)
    inc = config_for_replay(reg["incumbent"])
    cand = apply(reg["incumbent"], srch["candidate"])
    step = INTERVAL_MS[inc.data.interval]
    seed_ms = max(inc.live.bootstrap_days * 86_400_000, 3 * 86_400_000)
    frames = {a: fetch(f"{a}{inc.data.quote}", t0 - seed_ms, now_ms) for a in inc.data.assets}
    panel = build_panel(frames, step, "FORWARD_PUBLIC", "binance_spot_public", inc.data.stale_after_minutes, now_ms)
    start = int(np.searchsorted(panel.ts, t0, side="right"))      # first bar that opened after T0
    end = len(panel.ts)
    out = {"cycle": reg["cycle"], "t0_ms": t0, "first_bar_ts": int(panel.ts[start]) if start < end else None,
           "last_bar_ts": int(panel.ts[-1]), "bars": end - start, "fingerprint": panel.fingerprint()}
    res = {}
    for who, cfg in (("candidate", cand), ("incumbent", inc)):
        mem = memory_table(panel, cfg, _min_start(cfg), end) if cfg.strategy.name == "memory_match" else None
        r, met = simulate(cfg, panel, mem, start, end, f"forward_{who}")
        res[who] = {"net_pnl": met["net_pnl"], **{f"trade_{k}": v for k, v in trade_stats(r.trades).items()}}
    g = GATES["forward"]
    c = res["candidate"]
    gates = {"F1_positive": c["net_pnl"] > 0, "F2_t": c["trade_t"] is not None and c["trade_t"] >= g["z"],
             "F3_beats_incumbent": c["net_pnl"] > res["incumbent"]["net_pnl"]}
    verdict = "INCONCLUSIVE" if c["trade_n"] < g["min_trades"] else ("VALIDATED" if all(gates.values()) else "FORWARD_FAILED")
    out.update({"results": res, "gates": gates, "verdict": verdict,
                "evaluated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    _write(d / "forward.json", out)
    events.emit("EVOLVE", "forward_done", f"EVOLVE {reg['cycle']}: {verdict}", cycle=reg["cycle"])
    return out


def cycle_summary(d: Path) -> dict:
    reg = _read(d / "registration.json") or {}
    srch, scr, fwd = _read(d / "search.json"), _read(d / "screen.json"), _read(d / "forward.json")
    stage = "registered"
    verdict = None
    for name, obj in (("search", srch), ("screen", scr), ("forward", fwd)):
        if obj:
            stage, verdict = name, obj.get("verdict")
    deployable = verdict == "VALIDATED"
    return {"cycle": reg.get("cycle", d.name), "name": reg.get("name"), "registered_utc": reg.get("registered_utc"),
            "n_configs": reg.get("n_configs"), "space": reg.get("space"), "hash": reg.get("hash"),
            "data": reg.get("data"), "stage": stage, "verdict": verdict, "search": srch, "screen": scr,
            "forward": fwd, "forward_status": forward_status(d) if scr else None, "deployable": deployable,
            "proposal_toml": _toml(srch["candidate"]) if deployable else None}


def _toml(combo: dict) -> str:
    lines = []
    for sec, kv in overrides(combo).items():
        lines.append(f"[{sec}]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in kv.items()]
    return "\n".join(lines)


def all_cycles(root: Path | None = None) -> list[dict]:
    root = root or EVOLVE_DIR
    if not root.exists():
        return []
    return [cycle_summary(d) for d in sorted(root.iterdir(), reverse=True) if (d / "registration.json").exists()]


# ----------------------------------------------------------------------------- performance analysis
def _group(trades: pd.DataFrame, key) -> list[dict]:
    g = trades.assign(_r=trades["net_pnl"] / trades["notional"] * 1e4,
                      _w=(trades["net_pnl"] > 0) * 100.0).groupby(key)
    out = pd.DataFrame({"trades": g.size(), "net_pnl": g["net_pnl"].sum(), "mean_bps": g["_r"].mean(),
                        "win_rate_pct": g["_w"].mean()})
    return [{"key": _py(k), **{c: round(float(v), 4) for c, v in r.items()}} for k, r in out.iterrows()]


def analyze_trades(trades: pd.DataFrame, rejections: dict | None = None, random_pct: float | None = None,
                   signal_quality: dict | None = None) -> dict:
    """Deterministic diagnosis of one set of trades. Facts + fixed thresholds; no parameter advice."""
    rejections = rejections or {}
    f = []

    def add(code, severity, text):
        f.append({"code": code, "severity": severity, "text": text})

    n = len(trades)
    out = {"trades": n}
    if not n:
        tot = sum(rejections.values())
        if tot:
            top, cnt = max(rejections.items(), key=lambda kv: kv[1])
            add("NO_TRADES", "critical", f"No trades: all {tot} opportunities were rejected; "
                f"{cnt / tot:.0%} by '{top}'.")
        else:
            add("NO_TRADES", "critical", "No trades and no opportunities in this period.")
    else:
        gross, fees, slip = trades["gross_pnl"].sum(), trades["fees"].sum(), trades["spread_slippage"].sum()
        costs = fees + slip
        st = trade_stats(trades)
        out.update({"net_pnl": float(trades["net_pnl"].sum()), "gross_pnl": float(gross), "costs": float(costs),
                    "fees": float(fees), "spread_slippage": float(slip), **{f"trade_{k}": v for k, v in st.items()},
                    "by_asset": _group(trades, "asset"), "by_exit": _group(trades, "exit_reason"),
                    "by_hour_utc": _group(trades.assign(hour=pd.to_datetime(trades["entry_ts"], unit="ms").dt.hour), "hour")})
        if n < 30:
            add("SMALL_SAMPLE", "warning", f"Only {n} trades: below the 30 needed for any conclusion.")
        if gross <= 0:
            add("NO_GROSS_EDGE", "critical", f"Gross P&L before costs is {gross:+.2f}: the timing itself loses "
                "money before fees and spread.")
        elif costs >= gross:
            add("COSTS_EXCEED_EDGE", "critical", f"Costs ({costs:.2f}) consumed {costs / gross:.0%} of gross P&L "
                f"({gross:.2f}).")
        else:
            add("COST_SHARE", "info", f"Costs took {costs / gross:.0%} of gross P&L.")
        if st["t"] is not None:
            add("TRADE_T", "info" if st["t"] < 2 else "positive",
                f"Per-trade net return {st['mean_bps']:+.1f} bp, t = {st['t']:.2f} over {n} trades.")
        ex = out["by_exit"]
        worst = min(ex, key=lambda r: r["net_pnl"])
        if worst["net_pnl"] < 0 and len(ex) > 1:
            add("WORST_EXIT", "info", f"'{worst['key']}' exits lost {worst['net_pnl']:.2f} over {int(worst['trades'])} trades.")
        assets = out["by_asset"]
        top = max(assets, key=lambda r: r["trades"])
        if len(assets) > 1 and top["trades"] / n > 0.5:
            add("CONCENTRATION", "warning", f"{top['key']} accounts for {top['trades'] / n:.0%} of trades.")
    if random_pct is not None:
        if random_pct < 50:
            add("TIMING_NOT_BETTER_THAN_RANDOM", "critical", f"Beat only {random_pct:.0f}% of random-timing runs.")
        elif random_pct >= 95:
            add("TIMING_BEATS_RANDOM", "positive", f"Beat {random_pct:.0f}% of random-timing runs.")
        else:
            add("TIMING_INCONCLUSIVE", "info", f"Beat {random_pct:.0f}% of random-timing runs (95% needed).")
    if signal_quality and signal_quality.get("match"):
        m = signal_quality["match"]
        add("SIGNAL_QUALITY", "info", f"MATCH signals: {m.get('mean_directional_return_bps', 0):+.2f} bp directional "
            f"return vs {m.get('mean_predicted_edge_bps', 0):.2f} bp predicted (thinned z vs coin flip "
            f"{m.get('thinned_z_vs_coinflip', 0):.2f}).")
    if rejections:
        out["rejections"] = dict(sorted(rejections.items(), key=lambda kv: -kv[1]))
    out["findings"] = f
    return out


def analyze_run(run_dir: Path) -> dict:
    s = json.loads((run_dir / "summary.json").read_text())
    tp = run_dir / "trades.csv"
    tr = pd.read_csv(tp) if tp.exists() and tp.stat().st_size > 2 else pd.DataFrame()
    splits = {}
    for name, r in s["results"].items():
        t = tr[tr["split"] == name] if len(tr) else tr
        splits[name] = analyze_trades(t, r["metrics"].get("rejection_reasons"),
                                      (r["baselines"].get("random_timing") or {}).get("strategy_percentile"),
                                      r.get("signal_quality"))
        splits[name]["buy_and_hold_net_pnl"] = r["baselines"]["buy_and_hold_equal_weight"].get("net_pnl")
    return {"subject": s["run_id"], "kind": s["kind"], "strategy": s["config"]["strategy"]["name"],
            "note": s.get("note"), "splits": splits}


def analyze_paper(ledger_path: Path) -> dict:
    d = json.loads(ledger_path.read_text())
    tr = pd.DataFrame(d.get("trades") or [])
    rej: dict[str, int] = {}
    for x in d.get("decisions") or []:
        if x.get("status") == "REJECTED":
            for r in str(x.get("reasons", "")).split(";"):
                if r:
                    rej[r] = rej.get(r, 0) + 1
    return {"subject": "paper", "kind": d.get("kind"), "strategy": d.get("strategy"),
            "splits": {"paper": analyze_trades(tr, rej)}}


# ----------------------------------------------------------------------------- CLI
CYCLE1_SPACE = {                              # memory_match exits and thresholds (protocol: cycle 1)
    "memory.calibration": ["walk_forward", "none"],
    "strategy.cost_multiple": [1.0, 1.5, 2.0],
    "strategy.min_edge_bps": [0.0, 10.0],
    "strategy.hold_bars": [3, 6, 12],
    "strategy.stop_loss_bps": [40, 80, 160],
    "strategy.take_profit_bps": [60, 120, 240],
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cit.evolve")
    ap.add_argument("cmd", choices=["analyze", "register-cycle1", "search", "screen", "forward", "status"])
    ap.add_argument("target", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        for c in all_cycles():
            print(c["cycle"], c["stage"], c["verdict"], c.get("forward_status") or "")
        return 0
    if a.cmd == "analyze":
        res = analyze_paper(ROOT / "state" / "paper" / "ledger.json") if a.target == "paper" \
            else analyze_run(ROOT / "runs" / a.target)
        for name, sp in res["splits"].items():
            print(f"== {name}: {sp['trades']} trades")
            for x in sp["findings"]:
                print(f"  [{x['severity']}] {x['code']}: {x['text']}")
        return 0
    from .pipeline import get_panel
    cfg = load_config()
    if a.cmd == "register-cycle1":
        panel = get_panel(cfg, False)
        print(register("memory-exits", CYCLE1_SPACE, cfg, panel, note="cycle 1: memory_match exits/thresholds, 80-day dataset"))
        return 0
    d = EVOLVE_DIR / a.target
    if a.cmd == "forward":
        from .live import feeds
        fetch = lambda sym, s, n: feeds.recent_klines(sym, cfg.data.interval, start_ms=s, now_ms=n)
        print(json.dumps(forward(d, fetch), indent=2, default=str))
        return 0
    reg = _load_reg(d)
    panel = get_panel(config_for_replay(reg["incumbent"]), False)
    fn = search if a.cmd == "search" else screen
    print(json.dumps(fn(d, panel), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
