"""Study 010 runner — implements reports/study_010_protocol.md exactly.

    python -m cit.study010 run      # walk-forward optimisation of momentum_engine; writes reports/study_010/
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
import time
from math import sqrt

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .data.store import load_panel
from .splits import make_splits
from .wfo import walk_forward

OUT = ROOT / "reports" / "study_010"
DATA = {"dataset": "history_2y", "start_date": "2024-09-20", "end_date": "2026-09-20"}
EMBARGO_008, MIN_START_008 = 2016 + 864, 2016 + 288 + 7
EXPECTED_RANGE = (31_536, 168_192)               # protocol: bars 31,536 ... 168,191
TRAIN, TEST = 25_920, 8_640
FINGERPRINT = "1dbfcec90a63a405"


def grid() -> list[dict]:
    out = []
    for fam, p, sg, thr, H in itertools.product(("trend", "rel"), (48, 288), (1, -1), (1.5, 2.0), (12, 48, 288)):
        k = sqrt(H / 6)
        out.append({"momentum.family": fam, "momentum.param": p, "momentum.sign": sg, "momentum.threshold": thr,
                    "momentum.horizon_bars": H, "strategy.hold_bars": H,
                    "strategy.stop_loss_bps": round(80 * k, 1), "strategy.take_profit_bps": round(120 * k, 1)})
    return out


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


def run() -> None:
    if (OUT / "summary.json").exists():
        raise SystemExit("study 010 has already been run; it is run once only")
    cfg = load_config(overrides={"data": DATA, "strategy": {"name": "momentum_engine"},
                                 "momentum": {"gate": "none", "min_history": 200}})
    panel = load_panel(cfg)
    if panel.fingerprint() != FINGERPRINT:
        raise SystemExit(f"unexpected data fingerprint {panel.fingerprint()}")
    sp = make_splits(len(panel.ts), dataclasses.replace(cfg.splits, embargo_bars=EMBARGO_008), MIN_START_008)
    lo, hi = sp["dev"].start, sp["val"].end
    if (lo, hi) != EXPECTED_RANGE:
        raise SystemExit(f"range {(lo, hi)} differs from the protocol {EXPECTED_RANGE}")
    assert hi <= sp["test"].start, "the sealed test split must not be touched"
    OUT.mkdir(parents=True, exist_ok=True)
    combos = grid()
    assert len(combos) == 48
    _log(f"panel {panel.fingerprint()}, range {lo}..{hi}, {len(combos)} configurations")
    r = walk_forward(panel, cfg.to_dict(), combos, lo, hi, TRAIN, TEST, random_draws=1000, seed=0, progress=_log)
    folds = r["folds"].copy()
    for c in ("train_from", "test_from", "test_to"):
        folds[c] = pd.to_datetime(folds[c], unit="ms").dt.strftime("%Y-%m-%d")
    folds["chosen_config"] = folds["chosen_config"].map(lambda c: c if isinstance(c, str) else json.dumps(c))
    folds.to_csv(OUT / "folds.csv", index=False)
    names = [f"{c['momentum.family']}{c['momentum.param']}{'+' if c['momentum.sign'] == 1 else '-'}"
             f"{c['momentum.threshold']}_H{c['momentum.horizon_bars']}" for c in combos]
    pd.DataFrame(r["train_matrix"], columns=names).to_csv(OUT / "train_net_by_fold.csv", index_label="fold")
    pd.DataFrame(r["test_matrix"], columns=names).to_csv(OUT / "test_net_by_fold.csv", index_label="fold")
    s = r["summary"]
    s.update({"S1_positive": s["wfo_total_net"] > 0, "S2_above_random_p95": s["wfo_total_net"] > s["random_p95"],
              "range": [lo, hi], "test_split": "SEALED", "grid": combos, "fingerprint": panel.fingerprint(),
              "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    s["verdict"] = "PASS" if (s["S1_positive"] and s["S2_above_random_p95"]) else "FAIL"
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=float))
    _log(json.dumps({k: v for k, v in s.items() if k != "grid"}, default=float))


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
