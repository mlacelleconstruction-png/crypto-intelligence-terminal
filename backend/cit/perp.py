"""Hourly perpetual-futures candles of the project's 8 coins from Binance's public archive (read-only). Added for study 020.

    python -m cit.perp sample      # one month outside the study, to check the format; saved nowhere
    python -m cit.perp fetch       # dataset carry_2021, once
    python -m cit.perp fill        # dataset carry_2021_days, once: days missing from the monthly files (Amendment 1)

Prices only: no account, no order, no key. Files and checksums go through `cit.live.feeds.public_get_file` and are parsed by
`cit.archive.parse_month`. A dataset is fetched once; if any file fails three times, no manifest is written.
"""
from __future__ import annotations

import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .archive import ATTEMPTS, FIELDS, PAUSE_S, _sha, _write, parse_month
from .config import ROOT, load_config
from .live.feeds import FeedError, public_get_file

URL = "https://data.binance.vision/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{month}.zip"
DAY_URL = URL.replace("/monthly/", "/daily/").replace("{month}", "{day}")
BASE = ROOT / "data" / "raw" / "binance_futures" / "perp_1h"
DATASET, FILL = "carry_2021", "carry_2021_days"
FILL_ASSETS, CONTROL_DAY = ["SOL", "XRP"], "2022-03-01"
FILL_DAYS = ["2022-02-26", "2022-02-27", "2022-02-28", CONTROL_DAY, "2022-04-01", "2022-04-02"]
HOUR_MS = 3_600_000


def _months(a: str, b: str) -> list[str]:
    return np.arange(np.datetime64(a, "M"), np.datetime64(b, "M") + 1).astype(str).tolist()


MONTHS = _months("2021-01", "2026-04") + _months("2026-09", "2026-11")      # the months in between hold no evaluated week


def download(sym: str, month: str, get=public_get_file, sleep=time.sleep) -> tuple[pd.DataFrame, str]:
    """Hourly candles [ts, open, high, low, close, qv] of one month (or day, yyyy-mm-dd) and the zip's SHA-256."""
    url = DAY_URL.format(sym=sym, day=month) if len(month) == 10 else URL.format(sym=sym, month=month)
    for i in range(ATTEMPTS):
        try:
            data = get(url)
            df = parse_month(sym, month, data, get(url + ".CHECKSUM").decode("ascii"), "1h", HOUR_MS)
            return df.rename(columns={"day": "ts"}), _sha(data)
        except (FeedError, ValueError):
            if i == ATTEMPTS - 1:
                raise
            sleep(PAUSE_S)
    raise AssertionError("unreachable")


def fetch_dataset(assets: list[str], dataset: str = DATASET, months: list[str] = MONTHS, quote: str = "USDT", base: Path = BASE,
                  get=public_get_file, workers: int = 12, log=print, sleep=time.sleep) -> dict:
    out = base / dataset
    if (out / "manifest.json").exists():
        raise SystemExit(f"perpetual dataset {dataset!r} already exists; it is fetched once and never replaced")
    jobs = [(a, m) for a in assets for m in months]

    def one(job):
        try:
            return download(f"{job[0]}{quote}", job[1], get, sleep)
        except (FeedError, ValueError) as e:
            return f"{job[0]} {job[1]}: {e}"
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = dict(zip(jobs, pool.map(one, jobs)))
    if failed := [v for v in got.values() if isinstance(v, str)]:
        for line in failed:
            log(f"  FAILED {line}")
        raise SystemExit(f"{len(failed)} of {len(jobs)} files failed {ATTEMPTS} times; no dataset written")
    out.mkdir(parents=True, exist_ok=True)
    man = {"kind": "HISTORICAL", "source": "binance_archive_um_futures", "endpoint": DAY_URL if len(months[0]) == 10 else URL, "interval": "1h", "dataset": dataset,
           "months": months, "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "assets": {}}
    for a in assets:
        df = pd.concat([got[a, m][0] for m in months], ignore_index=True)
        buf = io.BytesIO()
        df.to_parquet(buf, index=False)
        _write(out / f"{a}{quote}.parquet", buf.getvalue())
        man["assets"][a] = {"symbol": f"{a}{quote}", "rows": len(df), "first_ts": int(df["ts"].iloc[0]),
                            "last_ts": int(df["ts"].iloc[-1]), "sha256_16": _sha(buf.getvalue())[:16],
                            "zip_sha256": {m: got[a, m][1] for m in months}}
        log(f"  {a}{quote}: {len(df)} candles from {len(months)} files")
    _write(out / "manifest.json", json.dumps(man, indent=1).encode())
    log(f"{dataset}: {len(jobs)} files in {time.monotonic() - t0:.0f} s")
    return man


def load_perp(assets: list[str], dataset: str = DATASET, base: Path = BASE) -> dict[str, pd.DataFrame]:
    """asset -> candles with index ts (open time, ms). Refuses a file that no longer matches the manifest."""
    man, out = json.loads((base / dataset / "manifest.json").read_text()), {}
    for a in assets:
        m = man["assets"][a]
        data = (base / dataset / f"{m['symbol']}.parquet").read_bytes()
        if _sha(data)[:16] != m["sha256_16"]:
            raise ValueError(f"{m['symbol']} does not match its manifest")
        out[a] = pd.read_parquet(io.BytesIO(data)).set_index("ts")[FIELDS]
    return out


def filled(monthly: dict[str, pd.DataFrame], daily: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """The monthly candles plus the hours that only the daily files have. Stops if a candle that both have differs."""
    out = dict(monthly)
    for a, d in daily.items():
        both = d.index.intersection(monthly[a].index)
        if not len(both) or not d.loc[both].equals(monthly[a].loc[both]):
            raise SystemExit(f"{a}: daily and monthly files disagree (or share no hour): the protocol needs an amendment first")
        out[a] = pd.concat([monthly[a], d.drop(index=both)]).sort_index()
    return out


def fingerprint(dataset: str = DATASET, base: Path = BASE) -> str:
    man = json.loads((base / dataset / "manifest.json").read_text())
    return _sha("".join(v["sha256_16"] for _, v in sorted(man["assets"].items())).encode())[:16]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "sample":
        d = download("BTCUSDT", "2020-12")[0]
        print(f"BTCUSDT 2020-12: {len(d)} hourly candles, columns {list(d.columns)}, checksum OK")
    elif cmd == "fetch":
        c = load_config()
        fetch_dataset(c.data.assets, quote=c.data.quote)
    elif cmd == "fill":
        fetch_dataset(FILL_ASSETS, FILL, FILL_DAYS)
    else:
        raise SystemExit("usage: python -m cit.perp sample | fetch | fill")
