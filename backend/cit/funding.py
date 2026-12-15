"""Historical perpetual-futures funding rates (public, read-only). Added for study 015.

    python -m cit.funding fetch --dataset history_2020 --start 2019-12-01 --end 2024-09-20

Every request goes through `cit.live.feeds.public_get` (GET only, allowlisted public paths,
no credentials). A dataset is fetched once: an existing manifest is never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT, load_config
from .live.feeds import public_get

URL = "https://fapi.binance.com/fapi/v1/fundingRate"
BASE = ROOT / "data" / "raw" / "binance_futures" / "funding"
PAGE = 1000


def _date_ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def fetch_funding(symbol: str, start_ms: int, end_ms: int, get=public_get, pause_s: float = 0.3) -> pd.DataFrame:
    """Funding prints with funding time in [start_ms, end_ms), oldest first."""
    rows, cursor = [], start_ms
    while cursor < end_ms:
        batch = get(URL, {"symbol": symbol, "startTime": cursor, "endTime": end_ms - 1, "limit": PAGE}, timeout=30.0)
        if not batch:
            break
        rows.extend(batch)
        last = int(batch[-1]["fundingTime"])
        if len(batch) < PAGE or last + 1 >= end_ms:
            break
        cursor = last + 1
        time.sleep(pause_s)
    df = pd.DataFrame({"funding_time": [int(r["fundingTime"]) for r in rows],
                       "funding_rate": [float(r["fundingRate"]) for r in rows]}, columns=["funding_time", "funding_rate"])
    df = df.astype({"funding_time": "int64", "funding_rate": "float64"})
    df = df[(df["funding_time"] >= start_ms) & (df["funding_time"] < end_ms)]
    return df.drop_duplicates("funding_time").sort_values("funding_time").reset_index(drop=True)


def fetch_dataset(dataset: str, start: str, end: str, assets: list[str], quote: str = "USDT",
                  base: Path = BASE, get=public_get, log=print) -> dict:
    out = base / dataset
    if (out / "manifest.json").exists():
        raise SystemExit(f"funding dataset {dataset!r} already exists; it is fetched once and never replaced")
    out.mkdir(parents=True, exist_ok=True)
    start_ms, end_ms = _date_ms(start), _date_ms(end)
    man = {"kind": "HISTORICAL", "source": "binance_usdm_funding", "endpoint": URL, "dataset": dataset,
           "requested_start_ms": start_ms, "requested_end_ms": end_ms,
           "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "assets": {}}
    for a in assets:
        sym = f"{a}{quote}"
        df = fetch_funding(sym, start_ms, end_ms, get=get)
        bad = int((~np.isfinite(df["funding_rate"])).sum())
        path = out / f"{sym}.parquet"
        df.to_parquet(path, index=False)
        gaps = np.diff(df["funding_time"].to_numpy()) if len(df) > 1 else np.array([], dtype="int64")
        man["assets"][a] = {"symbol": sym, "file": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                            "rows": len(df), "first_ts": int(df["funding_time"].iloc[0]) if len(df) else None,
                            "last_ts": int(df["funding_time"].iloc[-1]) if len(df) else None, "non_finite": bad,
                            "max_gap_hours": round(float(gaps.max()) / 3.6e6, 2) if len(gaps) else None,
                            "sha256_16": hashlib.sha256(path.read_bytes()).hexdigest()[:16]}
        log(f"  {sym}: {len(df)} prints, first {pd.Timestamp(man['assets'][a]['first_ts'], unit='ms') if len(df) else '-'}")
    (out / "manifest.json").write_text(json.dumps(man, indent=2))
    return man


def load_funding(dataset: str, assets: list[str], base: Path = BASE) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """asset -> (funding times ms, rates), oldest first. Missing assets map to empty arrays."""
    man = json.loads((base / dataset / "manifest.json").read_text())
    out = {}
    for a in assets:
        m = man["assets"].get(a)
        if not m or not m["rows"]:
            out[a] = (np.array([], dtype="int64"), np.array([], dtype="float64"))
            continue
        df = pd.read_parquet(base / dataset / f"{m['symbol']}.parquet")
        df = df[np.isfinite(df["funding_rate"])]
        out[a] = (df["funding_time"].to_numpy("int64"), df["funding_rate"].to_numpy("float64"))
    return out


def funding_fingerprint(dataset: str, base: Path = BASE) -> str:
    man = json.loads((base / dataset / "manifest.json").read_text())
    return hashlib.sha256("".join(v["sha256_16"] for _, v in sorted(man["assets"].items())).encode()).hexdigest()[:16]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.funding")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--dataset", required=True)
    f.add_argument("--start", required=True)
    f.add_argument("--end", required=True)
    args = ap.parse_args(argv)
    cfg = load_config()
    fetch_dataset(args.dataset, args.start, args.end, cfg.data.assets, cfg.data.quote)


if __name__ == "__main__":
    main()
