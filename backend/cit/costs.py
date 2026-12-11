"""Measured per-asset execution costs from study 005 (roadmap: use measured costs in backtests).

The study 005 protocol fixed the consequence in advance: each asset's adopted per-side cost
(spread + slippage, fee excluded) = max(3 bp, p75 of its $1k cost [, high-vol p75 if H2 is
material]). It never goes below the 3 bp assumption, so measurement can only make backtests more
conservative. This module only READS `reports/study_005/results.json`; it computes nothing.

Switch on with `[execution] cost_model = "measured"` (code default "assumed" = old behaviour).
`load_config` then copies the adopted costs into `execution.measured_cost_bps`, so each saved
run records the exact per-asset numbers it used and replays without this file.

    python -m cit.costs show      # what "measured" would use, or why it is not available yet
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from .config import ROOT

RESULTS = ROOT / "reports" / "study_005" / "results.json"


def study005_costs(path: Path | None = None) -> dict[str, float]:
    """Adopted per-asset per-side cost (bp) from study 005. Raises if study 005 has not reported."""
    path = path or RESULTS
    if not path.exists():
        raise ValueError("cost_model = measured needs study 005's results (reports/study_005/results.json); "
                         "its window closes on 2026-12-25 at the earliest. Use cost_model = assumed until then.")
    res = json.loads(path.read_text())
    if res.get("study") != "005" or "primary" not in res:
        raise ValueError(f"{path} is not a study 005 results file")
    out = {}
    for row in res["primary"]:
        c = row.get("adopted_cost_bps")
        if c is None or not math.isfinite(c):
            raise ValueError(f"study 005 has no finite adopted cost for {row.get('asset')!r} "
                             "(book too thin at $1k); measured costs cannot be used for it")
        out[row["asset"]] = float(c)
    return out


def describe(path: Path | None = None) -> dict:
    try:
        costs = study005_costs(path)
    except ValueError as e:
        return {"available": False, "reason": str(e)}
    res = json.loads((path or RESULTS).read_text())
    return {"available": True, "label": res.get("label"), "window": res.get("window", {}).get("end_ts"),
            "per_side_cost_bps": costs, "assumed_bps": 3.0,
            "note": "per side, spread + slippage; the 10 bp fee is added separately"}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.costs")
    ap.add_argument("cmd", choices=["show"])
    ap.parse_args(argv)
    print(json.dumps(describe(), indent=2))


if __name__ == "__main__":
    main()
