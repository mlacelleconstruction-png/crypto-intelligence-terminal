"""Daily Wikipedia page views (public, read-only). Added for study 018.

    python -m cit.pageviews fetch --dataset attention_2020 --start 2020-08-01 --end 2026-11-30

English Wikipedia, all devices, agent type "user", from Wikimedia's public API (CC0, no key). Every request goes
through `cit.live.feeds.public_get` (GET only, allowlisted public paths, generic client name). Requests are spaced
out because Wikimedia rate-limits quick calls. A dataset is fetched once: an existing manifest is never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT
from .live.feeds import FeedError, public_get

URL = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{}/daily/{}/{}"
BASE = ROOT / "data" / "raw" / "wikimedia" / "pageviews"
# The coins of study 018: their article kept one title through the evaluation (see the protocol).
ARTICLES = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana_(blockchain_platform)", "DOGE": "Dogecoin",
            "ADA": "Cardano_(blockchain_platform)"}
DAY_MS = 86_400_000
PAUSE_S, LIMITED_WAIT_S, ATTEMPTS = 5.0, 60.0, 4


def _date_ms(iso: str) -> int:
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def _get(url: str, get, sleep) -> dict:
    """One request; a rate limit (HTTP 429) waits a minute and tries again, anything else is raised at once."""
    for i in range(ATTEMPTS):
        try:
            return get(url, timeout=60.0)
        except FeedError as e:
            if "HTTP 429" not in str(e) or i == ATTEMPTS - 1:
                raise
            sleep(LIMITED_WAIT_S)
    raise AssertionError("unreachable")


def fetch_views(article: str, start_ms: int, end_ms: int, get=public_get, sleep=time.sleep) -> pd.DataFrame:
    """Daily views for days in [start_ms, end_ms), oldest first. Days the API omits stay missing (never filled)."""
    def day(ms: int) -> str:
        return pd.Timestamp(ms, unit="ms").strftime("%Y%m%d")
    items = _get(URL.format(article, day(start_ms), day(end_ms - DAY_MS)), get, sleep)["items"]
    for it in items:
        if (it["project"], it["article"], it["access"], it["agent"], it["granularity"]) != (
                "en.wikipedia", article, "all-access", "user", "daily"):
            raise ValueError(f"unexpected page-view row {it}")
    df = pd.DataFrame({"day": [_date_ms(it["timestamp"][:8]) for it in items],
                       "views": [int(it["views"]) for it in items]}, columns=["day", "views"])
    df = df.astype({"day": "int64", "views": "int64"})
    if df["day"].duplicated().any() or not df["day"].between(start_ms, end_ms - 1).all():
        raise ValueError(f"{article}: duplicate days or days outside the request")
    return df.sort_values("day").reset_index(drop=True)


def fetch_dataset(dataset: str, start: str, end: str, articles: dict[str, str] = ARTICLES, base: Path = BASE,
                  get=public_get, sleep=time.sleep, log=print) -> dict:
    out = base / dataset
    if (out / "manifest.json").exists():
        raise SystemExit(f"page-view dataset {dataset!r} already exists; it is fetched once and never replaced")
    out.mkdir(parents=True, exist_ok=True)
    start_ms, end_ms = _date_ms(start), _date_ms(end)
    man = {"kind": "HISTORICAL", "source": "wikimedia_pageviews", "endpoint": URL, "licence": "CC0", "dataset": dataset,
           "requested_start_ms": start_ms, "requested_end_ms": end_ms,
           "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "assets": {}}
    for i, (asset, article) in enumerate(articles.items()):
        if i:
            sleep(PAUSE_S)
        df = fetch_views(article, start_ms, end_ms, get=get, sleep=sleep)
        if df.empty:
            raise SystemExit(f"no page views for {article}")
        path = out / f"{asset}.parquet"
        df.to_parquet(path, index=False)
        first, last = int(df["day"].iloc[0]), int(df["day"].iloc[-1])
        missing = (last - first) // DAY_MS + 1 - len(df)
        man["assets"][asset] = {"article": article, "file": path.name, "rows": len(df), "first_day": first, "last_day": last,
                                "missing_days_inside": missing,
                                "sha256_16": hashlib.sha256(path.read_bytes()).hexdigest()[:16]}
        log(f"  {asset} {article}: {len(df)} days, {pd.Timestamp(first, unit='ms').date()} .. "
            f"{pd.Timestamp(last, unit='ms').date()}, {missing} missing inside")
    (out / "manifest.json").write_text(json.dumps(man, indent=2))
    return man


def load_views(dataset: str, assets: list[str], base: Path = BASE) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """asset -> (day starts in ms, views), oldest first. Refuses a file that no longer matches its manifest."""
    man = json.loads((base / dataset / "manifest.json").read_text())
    out = {}
    for a in assets:
        m = man["assets"][a]
        path = base / dataset / m["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest()[:16] != m["sha256_16"]:
            raise ValueError(f"{path} does not match its manifest")
        df = pd.read_parquet(path)
        out[a] = (df["day"].to_numpy("int64"), df["views"].to_numpy("float64"))
    return out


def views_fingerprint(dataset: str, base: Path = BASE) -> str:
    man = json.loads((base / dataset / "manifest.json").read_text())
    return hashlib.sha256("".join(v["sha256_16"] for _, v in sorted(man["assets"].items())).encode()).hexdigest()[:16]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.pageviews")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    for name in ("dataset", "start", "end"):
        f.add_argument(f"--{name}", required=True)
    args = ap.parse_args(argv)
    fetch_dataset(args.dataset, args.start, args.end)


if __name__ == "__main__":
    main()
