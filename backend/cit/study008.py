"""Study 008 runner — implements reports/study_008_protocol.md exactly.

    python -m cit.study008 search     # Part A (confirmatory) + Part B search; selection on DEV only
    python -m cit.study008 validate   # single validation check + backtest of the selection (S3)
    python -m cit.study008 compare    # Part C: fixed strategy comparison (descriptive)
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time
from math import erf, sqrt

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.momentum import momentum_features, signal_mask
from .evaluation import cross_sectional_mean
from .pipeline import run_pipeline
from .splits import make_splits
from .study import stats, thin_mask

OUT = ROOT / "reports" / "study_008"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
EMBARGO = 2016 + 864
MIN_START = 2016 + 288 + 7
HORIZONS = [96, 288, 864]
LOOKBACKS = [48, 288, 2016]
BREAKOUT_N = [288, 2016]
THRESHOLDS = [1.0, 1.5, 2.0]
SIGNS = [1, -1]
MIN_THINNED, MIN_BLOCKS = 100, 30
TAKER_RT_BPS, MAKER_RT_BPS = 26.0, 6.0
EXTRA = tuple([("trend", L) for L in LOOKBACKS] + [("rel", L) for L in LOOKBACKS] + [("breakout", N) for N in BREAKOUT_N])
PART_A = {
    "A1_1d_relative_reversal": {"family": "rel", "param": 288, "threshold": 1.5, "sign": -1, "H": 288},
    "A2_7d_relative_momentum": {"family": "rel", "param": 2016, "threshold": 1.0, "sign": 1, "H": 864},
}


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def p_one_sided(t):
    return None if t is None or not np.isfinite(t) else 0.5 * (1 - erf(t / sqrt(2)))


def grid() -> list[dict]:
    out = []
    for fam in ("trend", "rel"):
        for L, thr, H, sg in itertools.product(LOOKBACKS, THRESHOLDS, HORIZONS, SIGNS):
            out.append({"family": fam, "param": L, "threshold": thr, "sign": sg, "H": H})
    for N, H, sg in itertools.product(BREAKOUT_N, HORIZONS, SIGNS):
        out.append({"family": "breakout", "param": N, "threshold": 1.0, "sign": sg, "H": H})
    return out


def block_stats(t: np.ndarray, ex_bps: np.ndarray, H: int) -> dict:
    """Primary statistic: mean excess per non-overlapping calendar block of H bars, t over blocks."""
    if not len(t):
        return {"n_blocks": 0, "mean_bps": None, "t": None}
    s = pd.Series(ex_bps).groupby(t // H).mean().to_numpy()
    st = stats(s)
    return {"n_blocks": int(len(s)), "mean_bps": st["mean_bps"], "t": st["t"]}


def scored(n: int, n_blocks: int) -> bool:
    return n >= MIN_THINNED and n_blocks >= MIN_BLOCKS


def select(dev_only: pd.DataFrame) -> dict:
    assert not any(c.startswith("val_") for c in dev_only.columns), "selection must not see validation data"
    ok = dev_only[dev_only["dev_scored"] & dev_only["dev_t"].notna()]
    if ok.empty:
        raise RuntimeError("no configuration met the minimum sample size")
    best = ok.sort_values(["dev_t", "H", "param"], ascending=[False, True, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best.items()}


class Evaluator:
    def __init__(self, panel):
        self.panel = panel
        self.f = momentum_features(panel, extra=EXTRA)
        lc = np.log(panel.close)
        self.fwd, self.mkt = {}, {}
        for H in HORIZONS:
            F = np.full(lc.shape, np.nan)
            F[:-H] = lc[H:] - lc[:-H]
            self.fwd[H] = F
            self.mkt[H] = cross_sectional_mean(panel.close, H)
        cfg = dataclasses.replace(load_config().splits, embargo_bars=EMBARGO)
        self.sp = make_splits(len(panel.ts), cfg, MIN_START)

    def evaluate(self, c: dict, ranges: list[tuple[int, int]]) -> dict:
        m = signal_mask(self.f, c["family"], c["param"], c["threshold"], "none", c["sign"])
        H = c["H"]
        sel = np.zeros(len(self.panel.ts), bool)
        for a, b in ranges:
            sel[a:b] = True
        m = m & sel[:, None]
        t, a = np.nonzero(m)                       # row-major => sorted by t
        y = self.fwd[H][t, a]
        ok = np.isfinite(y)
        t, a, y = t[ok], a[ok], y[ok]
        ex = y - self.mkt[H][t]
        keep = thin_mask(a, t, H)
        t, ex, y = t[keep], ex[keep] * 1e4, y[keep] * 1e4
        blk = block_stats(t, ex, H)
        per, raw = stats(ex), stats(y)
        return {"n": per["n"], "n_blocks": blk["n_blocks"], "t": blk["t"], "mean_bps": per["mean_bps"],
                "block_mean_bps": blk["mean_bps"], "signal_t": per["t"], "hit": per["hit"],
                "raw_mean_bps": raw["mean_bps"], "raw_t": raw["t"], "scored": scored(per["n"], blk["n_blocks"])}


def search() -> None:
    cfg = load_config(overrides={"data": DATA})
    panel = load_panel(cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    _log(f"panel {len(panel.assets)} x {len(panel.ts)} {panel.kind} fingerprint {panel.fingerprint()}")
    ev = Evaluator(panel)
    dev, val = ev.sp["dev"], ev.sp["val"]
    meta = {"dev": [dev.start, dev.end], "val": [val.start, val.end], "test_sealed": [ev.sp["test"].start, ev.sp["test"].end],
            "embargo_bars": EMBARGO, "fingerprint": panel.fingerprint(),
            "dates": {k: [time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.start] / 1000)),
                          time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.end - 1] / 1000))]
                      for k, s in ev.sp.items()}}
    # Part A: dev + validation combined, no tuning
    part_a = {}
    for name, c in PART_A.items():
        r = ev.evaluate(c, [(dev.start, dev.end), (val.start, val.end)])
        part_a[name] = {"config": c, **r, "p_one_sided": p_one_sided(r["t"]) if r["scored"] else None}
    ps = sorted(((v["p_one_sided"] if v["p_one_sided"] is not None else 1.0), k) for k, v in part_a.items())
    ok = True
    for i, (p, k) in enumerate(ps):
        part_a[k]["holm_threshold"] = 0.05 / (len(ps) - i)
        ok = ok and p < part_a[k]["holm_threshold"]
        part_a[k]["pass"] = ok
    # Part B: every configuration on both splits (validation columns are hidden from selection)
    rows = []
    for c in grid():
        rec = dict(c)
        for nm, s in (("dev", dev), ("val", val)):
            rec.update({f"{nm}_{k}": v for k, v in ev.evaluate(c, [(s.start, s.end)]).items()})
        rows.append(rec)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "part_a.json").write_text(json.dumps(part_a, indent=2, default=float))
    (OUT / "splits.json").write_text(json.dumps(meta, indent=2))
    sel = select(res[[c for c in res.columns if not c.startswith("val_")]])
    (OUT / "selection.json").write_text(json.dumps({
        "selected": sel, "configs_searched": len(res),
        "rule": f"max dev block-clustered EXCESS t, n>={MIN_THINNED} thinned signals and >={MIN_BLOCKS} blocks",
        "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, default=float))
    _log("Part A: " + json.dumps({k: (v["t"], v["pass"]) for k, v in part_a.items()}))
    _log(f"selected: {sel}")


def selected_overrides(sel: dict) -> dict:
    H = int(sel["H"])
    k = sqrt(H / 6)
    return {"data": DATA,
            "strategy": {"name": "momentum_engine", "hold_bars": H, "stop_loss_bps": round(80 * k, 1),
                         "take_profit_bps": round(120 * k, 1)},
            "momentum": {"family": sel["family"], "param": int(sel["param"]), "threshold": float(sel["threshold"]),
                         "gate": "none", "sign": int(sel["sign"]), "horizon_bars": H}}


def validate() -> None:
    if (OUT / "validation.json").exists():
        raise SystemExit("validation already done; it is run once only")
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    key = ["family", "param", "threshold", "sign", "H"]
    row = res.loc[(res[key] == pd.Series({k: sel[k] for k in key})).all(axis=1)].iloc[0]
    s1 = bool(row["val_scored"] and pd.notna(row["val_t"]) and row["val_t"] > 1.96)
    s2 = bool(pd.notna(row["val_raw_mean_bps"]) and row["val_raw_mean_bps"] > TAKER_RT_BPS)
    _log("backtest of the selected configuration (test sealed)")
    summ = run_pipeline(cfg_overrides=selected_overrides(sel), note="study_008 selected config (S3)",
                        progress=lambda f, m: None)
    vm = summ["results"]["val"]["metrics"]
    bl = summ["results"]["val"]["baselines"]
    rnd = bl.get("random_timing")
    s3 = bool(vm["net_pnl"] > 0 and rnd is not None and vm["net_pnl"] > rnd["p95"])
    out = {
        "selected": sel,
        "validation_signal": {k.removeprefix("val_"): row[k] for k in row.index if k.startswith("val_")},
        "metric": "excess over cross-sectional market move; t clustered by H-bar calendar blocks",
        "criteria": {"S1_statistical": s1, "S2_economic_taker": s2, "S3_trading": s3},
        "taker_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - TAKER_RT_BPS,
        "maker_upper_bound_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - MAKER_RT_BPS,
        "run_id": summ["run_id"], "selected_val_metrics": vm, "selected_val_baselines": bl,
        "selected_dev_metrics": summ["results"]["dev"]["metrics"],
        "test_split": "SEALED" if not (s1 and s2 and s3) else "ELIGIBLE FOR ONE CONFIRMATION RUN",
    }
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out["criteria"]))


COMPARE = {
    "memory_match": {"strategy": {"name": "memory_match"}},
    "momentum_30m": {"strategy": {"name": "momentum_30m"}},
    "momentum_engine_default": {"strategy": {"name": "momentum_engine"}},
}


def compare() -> None:
    """Part C: descriptive only. Uses the S3 run for the study 008 selection."""
    v = json.loads((OUT / "validation.json").read_text())
    runs = {}
    for name, ov in COMPARE.items():
        _log(f"Part C: {name}")
        s = run_pipeline(cfg_overrides={"data": DATA, **ov}, note=f"study_008 Part C {name}", progress=lambda f, m: None)
        runs[name] = s["run_id"]
    runs["study_008_selection"] = v["run_id"]
    rows = []
    for name, rid in runs.items():
        s = json.loads((ROOT / "runs" / rid / "summary.json").read_text())
        for sp in ("dev", "val"):
            r = s["results"][sp]
            m, bl = r["metrics"], r.get("baselines", {})
            rows.append({"strategy": name, "split": sp, "run_id": rid, "trades": m["total_trades"],
                         "net_pnl": m["net_pnl"], "return_pct": m["return_pct"], "max_dd_pct": m["max_drawdown_pct"],
                         "gross_pnl": m["gross_pnl_before_costs"], "costs": m["total_costs"],
                         "win_rate_pct": m["win_rate_pct"], "avg_trade_minutes": m["avg_trade_minutes"],
                         "random_p95": (bl.get("random_timing") or {}).get("p95"),
                         "random_percentile": (bl.get("random_timing") or {}).get("strategy_percentile"),
                         "buy_and_hold": (bl.get("buy_and_hold_equal_weight") or {}).get("net_pnl"),
                         "start_bar": s["splits"][sp]["start"], "end_bar": s["splits"][sp]["end"]})
    pd.DataFrame(rows).to_csv(OUT / "comparison.csv", index=False)
    (OUT / "comparison.json").write_text(json.dumps({"runs": runs, "rows": rows}, indent=2, default=float))
    _log("Part C done: " + json.dumps(runs))


if __name__ == "__main__":
    {"search": search, "validate": validate, "compare": compare}[sys.argv[1] if len(sys.argv) > 1 else "search"]()
