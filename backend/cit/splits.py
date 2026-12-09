"""Chronological development / validation / sealed-test splits with embargo gaps."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import SplitConfig


@dataclass
class Split:
    name: str
    start: int        # first bar (inclusive) on which trading decisions are allowed
    end: int          # exclusive

    @property
    def bars(self) -> int:
        return self.end - self.start


def make_splits(n_bars: int, cfg: SplitConfig, min_start: int = 0) -> dict[str, Split]:
    """dev | embargo | val | embargo | test. The first `warmup_frac` of dev only seeds memory.
    `min_start` lets callers push trading past the feature warm-up (trailing-vol window)."""
    e = cfg.embargo_bars
    dev_end = int(n_bars * cfg.dev_frac)
    val_end = int(n_bars * (cfg.dev_frac + cfg.val_frac))
    dev_start = max(int(dev_end * cfg.warmup_frac), min_start)
    out = {
        "dev": Split("dev", dev_start, dev_end),
        "val": Split("val", dev_end + e, val_end),
        "test": Split("test", val_end + e, n_bars),
    }
    for s in out.values():
        if s.bars <= 0:
            raise ValueError(f"split {s.name} is empty — not enough data")
    return out


def record_test_unseal(path: Path, run_id: str, config_hash: str, data_fp: str) -> dict:
    """Append to the test-seal log and report how often the sealed period has been looked at."""
    log = json.loads(path.read_text()) if path.exists() else []
    prior = [x for x in log if x["data_fingerprint"] == data_fp]
    entry = {"run_id": run_id, "config_hash": config_hash, "data_fingerprint": data_fp,
             "unsealed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    log.append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log, indent=2))
    distinct = sorted({x["config_hash"] for x in prior} | {config_hash})
    warn = None
    if len(distinct) > 1:
        warn = (f"The sealed test period of this dataset has now been evaluated with {len(distinct)} different "
                f"configurations. It is no longer a clean hold-out; treat results as optimistically biased.")
    return {"previous_unseals": len(prior), "distinct_configs": len(distinct), "warning": warn}


def splits_dict(splits: dict[str, Split]) -> dict:
    return {k: {**asdict(v), "bars": v.bars} for k, v in splits.items()}
