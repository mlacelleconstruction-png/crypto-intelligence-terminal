"""Command line entry point.

    python -m cit.cli fetch                     # download historical candles (public API)
    python -m cit.cli validate                  # data quality report
    python -m cit.cli backtest                  # dev + validation backtest (test stays sealed)
    python -m cit.cli backtest --unseal-test    # also evaluate the sealed final test period
    python -m cit.cli backtest --synthetic      # pipeline demo on SYNTHETIC data
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cit")
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    sub.add_parser("validate")
    bt = sub.add_parser("backtest")
    bt.add_argument("--unseal-test", action="store_true")
    bt.add_argument("--synthetic", action="store_true")
    bt.add_argument("--strategy", default=None)
    bt.add_argument("--note", default="")
    args = ap.parse_args(argv)

    from .config import load_config
    cfg = load_config(args.config)

    if args.cmd == "fetch":
        from .data.store import fetch_dataset
        m = fetch_dataset(cfg)
        print(json.dumps({a: {"rows": v["rows"], "ok": v["validation"]["ok"]} for a, v in m["assets"].items()}, indent=2))
        return 0
    if args.cmd == "validate":
        from .data.store import load_panel
        p = load_panel(cfg)
        print(json.dumps(p.reports, indent=2))
        return 0
    if args.cmd == "backtest":
        from .pipeline import run_pipeline
        overrides = {"strategy": {"name": args.strategy}} if args.strategy else None
        res = run_pipeline(cfg_overrides=overrides, config_path=args.config, synthetic=args.synthetic,
                           unseal_test=args.unseal_test, note=args.note,
                           progress=lambda f, msg: print(f"[{f*100:5.1f}%] {msg}", flush=True))
        print(json.dumps(res["headline"], indent=2))
        print(f"run saved to runs/{res['run_id']}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
