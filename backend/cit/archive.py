"""Daily spot candles from Binance's public archive (read-only). Added for study 019.

    python -m cit.archive fetch --dataset wide_2020 --pairs ../reports/study_019_pairs.csv --start 2020-01 --end 2026-11

One zip per pair and month, each with a published SHA-256 checksum, no key. Every request goes through
`cit.live.feeds.public_get_file` (GET only, allowlisted paths). A dataset is fetched once: an existing manifest is never
overwritten. An interrupted download continues with the pairs that are not finished. Prices are stored as published;
the study decides which days are valid.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT
from .live.feeds import FeedError, public_get_file

URL = "https://data.binance.vision/data/spot/monthly/klines/{sym}/1d/{sym}-1d-{month}.zip"
BASE = ROOT / "data" / "raw" / "binance_archive" / "spot_1d"
START, END = "2020-01", "2026-11"                  # study 019's months
DAY_MS = 86_400_000
FIELDS = ["open", "high", "low", "close", "qv"]
CSV_COLUMNS, QV_COLUMN = 12, 7
MAX_CSV_BYTES = 1_000_000
MICROSECONDS_FROM = 10**14                         # times in ms stay below this; microseconds from 2025-01
ATTEMPTS, PAUSE_S = 3, 2.0
MAX_FAILURES = 25                                  # then stop asking: the archive or the network is down
LOG_EVERY = 25
SYMBOL = re.compile(r"[A-Z0-9]+USDT")
MONTH = re.compile(r"20[0-9]{2}-(0[1-9]|1[0-2])")
NUMBER = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")
CHECKSUM = re.compile(r"([0-9a-fA-F]{64})\s+(\S+)\s*")


@dataclass(frozen=True)
class Daily:
    """Daily candles of all pairs, aligned. NaN where the archive has no candle; nothing else is changed."""
    day: np.ndarray           # (D,) int64, UTC midnights in ms: every calendar day of the dataset's months
    symbols: list[str]        # sorted
    open: np.ndarray          # (D, A) float64
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    qv: np.ndarray            # dollar (quote) volume


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> None:
    """Whole file or nothing: an interruption never leaves half a file under the final name."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _month_ms(month: str) -> tuple[int, int]:
    """First midnight of the month (or of the day, yyyy-mm-dd) and of the next one."""
    m = np.datetime64(month, "D" if len(month) == 10 else "M")
    return tuple(int(x.astype("datetime64[ms]").astype("int64")) for x in (m, m + 1))


def _pairs_sha(path: Path) -> str:
    return _sha(Path(path).read_bytes().replace(b"\r\n", b"\n"))[:16]      # git may change the line endings


def read_pairs(path: Path, start: str = START, end: str = END) -> dict[str, list[str]]:
    """symbol -> its months within [start, end], without the missing ones, for the pairs marked `yes`."""
    out: dict[str, list[str]] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["use"] != "yes":
                continue
            sym, missing = row["symbol"], row["missing_months"].split()
            if not SYMBOL.fullmatch(sym) or sym in out:
                raise ValueError(f"{path}: bad or repeated symbol {sym!r}")
            if not all(MONTH.fullmatch(m) for m in (row["first_month"], row["last_month"], start, end, *missing)):
                raise ValueError(f"{path}: {sym} has a bad month")
            lo, hi = max(row["first_month"], start), min(row["last_month"], end)
            months = np.arange(np.datetime64(lo, "M"), np.datetime64(hi, "M") + 1).astype(str).tolist()
            out[sym] = [m for m in months if m not in missing]
            if not out[sym]:
                raise ValueError(f"{path}: {sym} has no file between {start} and {end}")
    if not out:
        raise ValueError(f"{path}: no pair is marked yes")
    return out


def _read_csv(name: str, zip_bytes: bytes) -> str:
    """The text of the zip's only member, read in memory."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            members = z.infolist()
            if [m.filename for m in members] != [f"{name}.csv"]:
                raise ValueError(f"{name}.zip: unexpected members {[m.filename for m in members][:5]}")
            if members[0].file_size > MAX_CSV_BYTES:
                raise ValueError(f"{name}.csv: {members[0].file_size} bytes, above the limit of {MAX_CSV_BYTES}")
            return z.read(members[0]).decode("ascii")
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError) as e:       # RuntimeError: encrypted, unknown method
        raise ValueError(f"{name}.zip: not a readable zip ({e})") from e


def parse_month(sym: str, month: str, zip_bytes: bytes, checksum_text: str, interval: str = "1d",
                step_ms: int = DAY_MS) -> pd.DataFrame:
    """One month of candles [day, open, high, low, close, qv]. ValueError on any checksum or format problem.
    Odd prices and zero volume are kept as they are. `day` is the open time in ms, also for shorter intervals."""
    name = f"{sym}-{interval}-{month}"
    grid = "a UTC midnight" if step_ms == DAY_MS else f"on the {interval} grid"
    want = CHECKSUM.fullmatch(checksum_text)
    if not want or want[2] != f"{name}.zip":
        raise ValueError(f"{name}.zip: unexpected checksum text {checksum_text[:120]!r}")
    if _sha(zip_bytes) != want[1].lower():
        raise ValueError(f"{name}.zip does not match its checksum")
    rows = [line.split(",") for line in _read_csv(name, zip_bytes).splitlines()]
    if rows and rows[0][0].strip('"').lower().startswith("open"):               # a header line
        rows = rows[1:]
    if not rows:
        raise ValueError(f"{name}.csv has no rows")
    rows = [r for i, r in enumerate(rows) if not i or r != rows[i - 1]]         # an exact repeat counts once (Amendment 2)
    lo, hi = _month_ms(month)
    days, prev = [], -1
    for r in rows:
        if len(r) != CSV_COLUMNS or not all(NUMBER.fullmatch(c) for c in r):
            raise ValueError(f"{name}.csv: not {CSV_COLUMNS} numbers: {','.join(r)[:200]!r}")
        t = int(r[0])
        day, rest = divmod(t, 1000) if t >= MICROSECONDS_FROM else (t, 0)
        if rest or day % step_ms or not lo <= day < hi:
            raise ValueError(f"{name}.csv: open time {t} is not {grid} of {month}")
        if day <= prev:
            raise ValueError(f"{name}.csv: open time {t} is repeated or out of order")
        days.append(day)
        prev = day
    cells = np.array([[float(r[i]) for i in (1, 2, 3, 4, QV_COLUMN)] for r in rows])
    return pd.DataFrame({"day": np.array(days, dtype="int64"), **{f: cells[:, i] for i, f in enumerate(FIELDS)}})


def _download(sym: str, month: str, get, sleep) -> tuple[pd.DataFrame, str]:
    """One month's candles and the zip's SHA-256. A failed file is downloaded again, checksum included."""
    url = URL.format(sym=sym, month=month)
    for i in range(ATTEMPTS):
        try:
            data = get(url)
            return parse_month(sym, month, data, get(url + ".CHECKSUM").decode("ascii")), _sha(data)
        except (FeedError, ValueError):
            if i == ATTEMPTS - 1:
                raise
            sleep(PAUSE_S)
    raise AssertionError("unreachable")


def _finished(out: Path, sym: str, months: list[str]) -> dict | None:
    """The record of a pair that an earlier, interrupted run completed, if its file is still intact."""
    try:
        rec = json.loads((out / f"{sym}.json").read_text())
        ok = rec["months"] == months and rec["sha256_16"] == _sha((out / f"{sym}.parquet").read_bytes())[:16]
    except (OSError, ValueError, KeyError):
        return None
    return rec if ok else None


def _save(out: Path, sym: str, months: list[str], frames: list[pd.DataFrame], zips: list[str]) -> dict:
    df = pd.concat(frames, ignore_index=True)
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    rec = {"rows": len(df), "first_day": int(df["day"].iloc[0]), "last_day": int(df["day"].iloc[-1]),
           "sha256_16": _sha(buf.getvalue())[:16], "months": months, "zip_sha256": dict(zip(months, zips))}
    _write(out / f"{sym}.parquet", buf.getvalue())
    _write(out / f"{sym}.json", json.dumps(rec, indent=1).encode())
    return rec


def fetch_dataset(dataset: str, pairs_path: Path, start: str = START, end: str = END, base: Path = BASE,
                  get=public_get_file, workers: int = 12, log=print, sleep=time.sleep) -> dict:
    out = base / dataset
    if (out / "manifest.json").exists():
        raise SystemExit(f"archive dataset {dataset!r} already exists; it is fetched once and never replaced")
    pairs = read_pairs(pairs_path, start, end)
    out.mkdir(parents=True, exist_ok=True)
    recs = {s: rec for s, months in pairs.items() if (rec := _finished(out, s, months))}
    todo = [s for s in pairs if s not in recs]
    n_files = sum(map(len, pairs.values()))
    log(f"{len(pairs)} pairs, {n_files} files; {len(recs)} pairs already on disk")
    failed: list[str] = []

    def fetch_symbol(sym: str) -> dict | None:
        got = []
        for month in pairs[sym]:
            if len(failed) >= MAX_FAILURES:
                return None
            try:
                got.append(_download(sym, month, get, sleep))
            except (FeedError, ValueError) as e:
                failed.append(f"{sym} {month}: {e}")
        if len(got) < len(pairs[sym]):
            return None
        return _save(out, sym, pairs[sym], [df for df, _ in got], [sha for _, sha in got])

    t0 = time.monotonic()
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        jobs = {pool.submit(fetch_symbol, s): s for s in todo}
        for i, job in enumerate(as_completed(jobs), 1):
            if rec := job.result():
                recs[jobs[job]] = rec
            if i % LOG_EVERY == 0 or i == len(jobs):
                log(f"  {i}/{len(jobs)} pairs, {sum(len(r['months']) for r in recs.values())}/{n_files} files on disk, "
                    f"{len(failed)} failed, {time.monotonic() - t0:.0f} s")
    finally:
        pool.shutdown(cancel_futures=True)             # on Ctrl+C or a full disk, do not start the remaining pairs
    if failed:
        for line in sorted(failed):
            log(f"  FAILED {line}")
        early = " (stopped early)" if len(failed) >= MAX_FAILURES else ""
        raise SystemExit(f"{len(failed)} files failed {ATTEMPTS} times{early}; no manifest written for {dataset!r}")

    syms = {s: {**{k: recs[s][k] for k in ("rows", "first_day", "last_day")}, "files": len(recs[s]["months"]),
                "sha256_16": recs[s]["sha256_16"]} for s in sorted(pairs)}
    man = {"kind": "HISTORICAL", "source": "binance_archive", "endpoint": URL, "interval": "1d", "dataset": dataset,
           "start": start, "end": end, "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "pairs_file": Path(pairs_path).name, "pairs_sha256_16": _pairs_sha(pairs_path),
           "totals": {"symbols": len(syms), "files": n_files, "rows": sum(v["rows"] for v in syms.values())},
           "symbols": syms}
    _write(out / "manifest.json", json.dumps(man, indent=2).encode())
    log(f"{dataset}: {man['totals']}")
    return man


def load_daily(dataset: str, pairs_path: Path | None = None, base: Path = BASE) -> Daily:
    """Refuses a file that no longer matches the manifest and, if `pairs_path` is given, another list of pairs."""
    man = json.loads((base / dataset / "manifest.json").read_text())
    syms = sorted(man["symbols"])
    if pairs_path is not None and (_pairs_sha(pairs_path) != man["pairs_sha256_16"]
                                   or sorted(read_pairs(pairs_path, man["start"], man["end"])) != syms):
        raise ValueError(f"{dataset!r} was not fetched with the list of pairs in {pairs_path}")
    day = np.arange(_month_ms(man["start"])[0], _month_ms(man["end"])[1], DAY_MS, dtype="int64")
    cols = {f: np.full((len(day), len(syms)), np.nan) for f in FIELDS}
    for a, sym in enumerate(syms):
        path = base / dataset / f"{sym}.parquet"
        data = path.read_bytes() if path.exists() else b""
        if _sha(data)[:16] != man["symbols"][sym]["sha256_16"]:
            raise ValueError(f"{path} is missing or does not match its manifest")
        df = pd.read_parquet(io.BytesIO(data))
        rows = (df["day"].to_numpy("int64") - day[0]) // DAY_MS
        for f in FIELDS:
            cols[f][rows, a] = df[f].to_numpy("float64")
    return Daily(day=day, symbols=syms, **cols)


def fingerprint(dataset: str, base: Path = BASE) -> str:
    man = json.loads((base / dataset / "manifest.json").read_text())
    return _sha("".join(v["sha256_16"] for _, v in sorted(man["symbols"].items())).encode())[:16]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.archive")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    for name in ("dataset", "pairs", "start", "end"):
        f.add_argument(f"--{name}", required=True)
    f.add_argument("--workers", type=int, default=12)
    args = ap.parse_args(argv)
    fetch_dataset(args.dataset, Path(args.pairs), args.start, args.end, workers=args.workers)


if __name__ == "__main__":
    main()
