"""Study 007 runner — implements reports/study_007_protocol.md exactly (ORDER FLOW: taker flow).

    python -m cit.study007 search     # Part A (confirmatory) + Part B search; selection on DEV only
    python -m cit.study007 validate   # single validation check of the selection (test stays sealed)
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .engines.orderflow import LOOKBACKS, flow_features, flow_mask
from .evaluation import cross_sectional_mean
from .splits import make_splits
from .study import stats, thin_mask
from .study004 import p_one_sided

OUT = ROOT / "reports" / "study_007"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
EMBARGO = 312                    # identical splits to study 004
MIN_START = 2 * 288 + 7
HORIZONS = [6, 12, 24]
THRESHOLDS = [1.5, 2.0, 2.5]
SIGNS = [1, -1]
MIN_THINNED = 300
TAKER_RT_BPS, MAKER_RT_BPS = 26.0, 6.0
MIN_ASSETS_POSITIVE = 6
PART_A = {
    "A1_1h_buy_pressure_continuation": {"L": 12, "threshold": 2.0, "sign": 1, "H": 12},
    "A2_5m_sell_burst_reversal": {"L": 1, "threshold": 2.5, "sign": -1, "H": 6},
}


def _log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def grid() -> list[dict]:
    return [{"L": L, "threshold": thr, "sign": sg, "H": H}
            for L, thr, H, sg in itertools.product(LOOKBACKS, THRESHOLDS, HORIZONS, SIGNS)]


def select(dev_only: pd.DataFrame) -> dict:
    assert not any(c.startswith("val_") for c in dev_only.columns), "selection must not see validation data"
    ok = dev_only[(dev_only["dev_n"] >= MIN_THINNED) & dev_only["dev_t"].notna()]
    if ok.empty:
        raise RuntimeError("no configuration met the minimum sample size")
    best = ok.sort_values(["dev_t", "H"], ascending=[False, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best.items()}


class Evaluator:
    def __init__(self, panel):
        self.panel = panel
        self.z = flow_features(panel)
        lc = np.log(panel.close)
        self.fwd, self.mkt = {}, {}
        for H in HORIZONS:
            F = np.full(lc.shape, np.nan)
            F[:-H] = lc[H:] - lc[:-H]
            self.fwd[H] = F
            self.mkt[H] = cross_sectional_mean(panel.close, H)
        cfg = dataclasses.replace(load_config().splits, embargo_bars=EMBARGO)
        self.sp = make_splits(len(panel.ts), cfg, MIN_START)

    def events(self, c: dict, ranges: list[tuple[int, int]]):
        """Thinned long signals in `ranges`: (asset, excess bp, raw bp). Labels end inside the range."""
        H = c["H"]
        m = flow_mask(self.z[c["L"]], c["threshold"], c["sign"])
        sel = np.zeros(len(self.panel.ts), bool)
        for a, b in ranges:
            sel[a:max(a, b - H)] = True                 # label must end inside the split
        m = m & sel[:, None]
        t, a = np.nonzero(m)                            # row-major => sorted by t
        y = self.fwd[H][t, a]
        ok = np.isfinite(y)
        t, a, y = t[ok], a[ok], y[ok]
        ex = y - self.mkt[H][t]
        keep = thin_mask(a, t, H)
        return a[keep], ex[keep] * 1e4, y[keep] * 1e4

    def evaluate(self, c: dict, ranges):
        _, ex, raw = self.events(c, ranges)
        return stats(ex), stats(raw)

    def by_asset(self, c: dict, ranges) -> dict:
        a, ex, _ = self.events(c, ranges)
        return {self.panel.assets[j]: (float(ex[a == j].mean()) if (a == j).any() else None)
                for j in range(len(self.panel.assets))}


def search() -> None:
    cfg = load_config(overrides={"data": DATA})
    panel = load_panel(cfg)
    OUT.mkdir(parents=True, exist_ok=True)
    _log(f"panel {len(panel.assets)} x {len(panel.ts)} {panel.kind} fingerprint {panel.fingerprint()}")
    ev = Evaluator(panel)
    dev, val = ev.sp["dev"], ev.sp["val"]
    meta = {"dev": [dev.start, dev.end], "val": [val.start, val.end],
            "test_sealed": [ev.sp["test"].start, ev.sp["test"].end], "embargo_bars": EMBARGO,
            "fingerprint": panel.fingerprint(),
            "dates": {k: [time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.start] / 1000)),
                          time.strftime("%Y-%m-%d %H:%M", time.gmtime(panel.ts[s.end - 1] / 1000))]
                      for k, s in ev.sp.items()}}
    part_a = {}
    for name, c in PART_A.items():
        ex, raw = ev.evaluate(c, [(dev.start, dev.end), (val.start, val.end)])
        part_a[name] = {"config": c, "excess": ex, "raw": raw, "p_one_sided": p_one_sided(ex["t"])}
    ps = sorted(((v["p_one_sided"] if v["p_one_sided"] is not None else 1.0), k) for k, v in part_a.items())
    ok = True
    for i, (p, k) in enumerate(ps):
        part_a[k]["holm_threshold"] = 0.05 / (len(ps) - i)
        ok = ok and p < part_a[k]["holm_threshold"]
        part_a[k]["pass"] = ok
    rows = []
    for c in grid():
        rec = dict(c)
        for nm, s in (("dev", dev), ("val", val)):
            ex, raw = ev.evaluate(c, [(s.start, s.end)])
            rec.update({f"{nm}_n": ex["n"], f"{nm}_t": ex["t"], f"{nm}_mean_bps": ex["mean_bps"], f"{nm}_hit": ex["hit"],
                        f"{nm}_raw_mean_bps": raw["mean_bps"], f"{nm}_raw_t": raw["t"]})
        rows.append(rec)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "all_configs.csv", index=False)
    (OUT / "part_a.json").write_text(json.dumps(part_a, indent=2, default=float))
    (OUT / "engines.json").write_text(json.dumps(meta, indent=2))
    sel = select(res[[c for c in res.columns if not c.startswith("val_")]])
    (OUT / "selection.json").write_text(json.dumps({
        "selected": sel, "configs_searched": len(res), "rule": "max dev EXCESS t of thinned long signals, n>=300",
        "selected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=2, default=float))
    _log("Part A: " + json.dumps({k: (v["excess"]["t"], v["pass"]) for k, v in part_a.items()}))
    _log(f"selected: {sel}")


def validate() -> None:
    sel = json.loads((OUT / "selection.json").read_text())["selected"]
    res = pd.read_csv(OUT / "all_configs.csv")
    key = ["L", "threshold", "sign", "H"]
    row = res.loc[(res[key] == pd.Series({k: sel[k] for k in key})).all(axis=1)].iloc[0]
    panel = load_panel(load_config(overrides={"data": DATA}))
    ev = Evaluator(panel)
    val = ev.sp["val"]
    cfg_sel = {"L": int(sel["L"]), "threshold": float(sel["threshold"]), "sign": int(sel["sign"]), "H": int(sel["H"])}
    per_asset = ev.by_asset(cfg_sel, [(val.start, val.end)])
    s1 = bool(pd.notna(row["val_t"]) and row["val_t"] > 1.96)
    s2 = bool(pd.notna(row["val_raw_mean_bps"]) and row["val_raw_mean_bps"] > TAKER_RT_BPS)
    s3 = sum(1 for v in per_asset.values() if v is not None and v > 0) >= MIN_ASSETS_POSITIVE
    out = {
        "selected": sel,
        "validation_signal": {"n": int(row["val_n"]), "mean_bps": row["val_mean_bps"], "t": row["val_t"],
                              "hit": row["val_hit"], "raw_mean_bps": row["val_raw_mean_bps"], "raw_t": row["val_raw_t"],
                              "metric": "excess over cross-sectional market move"},
        "validation_excess_by_asset_bps": per_asset,
        "criteria": {"S1_statistical": s1, "S2_economic_taker": s2, "S3_breadth": s3},
        "taker_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - TAKER_RT_BPS,
        "maker_upper_bound_net_bps": None if pd.isna(row["val_raw_mean_bps"]) else row["val_raw_mean_bps"] - MAKER_RT_BPS,
        "test_split": "SEALED" if not (s1 and s2 and s3) else "S4 BACKTEST REQUIRED BEFORE ANY TEST RUN",
    }
    (OUT / "validation.json").write_text(json.dumps(out, indent=2, default=float))
    _log(json.dumps(out["criteria"]))


if __name__ == "__main__":
    {"search": search, "validate": validate}[sys.argv[1] if len(sys.argv) > 1 else "search"]()
