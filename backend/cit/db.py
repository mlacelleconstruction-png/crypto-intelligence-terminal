"""Embedded storage: SQLite in WAL mode (Python standard library, no server).

Two databases:
  * state/cit.db       — the event log. The paper loop and the API are separate processes; WAL lets
                         one write while the other reads, so every process sees every event.
  * data/live/market.db — continuously ingested market data:
      - `candles`: completed live 5m candles (closed candles never change, so upserts are idempotent);
      - `snapshots`: an indexed MIRROR of the append-only JSONL recordings (order book, derivatives,
        RADAR). The JSONL files stay the source of truth — studies 005/006 were registered on them —
        and the mirror is synced from byte offsets, so it can always be rebuilt from the files.
Historical research datasets stay in parquet (write-once, fastest for the backtester).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

CANDLE_COLS = ("open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_buy_base", "taker_buy_quote")

SCHEMA_EVENTS = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, engine TEXT NOT NULL, kind TEXT NOT NULL,
    message TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
"""
SCHEMA_MARKET = """
CREATE TABLE IF NOT EXISTS candles (
    source TEXT NOT NULL, interval TEXT NOT NULL, asset TEXT NOT NULL, ts INTEGER NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL, quote_volume REAL, trades REAL,
    taker_buy_base REAL, taker_buy_quote REAL,
    PRIMARY KEY (source, interval, asset, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshots (
    kind TEXT NOT NULL, ts INTEGER NOT NULL, asset TEXT NOT NULL, file TEXT NOT NULL, line INTEGER NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY (kind, file, line));
CREATE INDEX IF NOT EXISTS snapshots_kind_ts ON snapshots(kind, ts);
CREATE TABLE IF NOT EXISTS sync_offsets (
    kind TEXT NOT NULL, file TEXT NOT NULL, byte_offset INTEGER NOT NULL, lines INTEGER NOT NULL,
    PRIMARY KEY (kind, file));
"""


def connect(path: Path, schema: str) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10.0, isolation_level=None)   # autocommit; explicit BEGIN when batching
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=10000")
    con.executescript(schema)
    return con


@contextmanager
def session(path: Path, schema: str):
    con = connect(path, schema)
    try:
        yield con
    finally:
        con.close()


# ----------------------------------------------------------------------------- candles
def upsert_candles(path: Path, source: str, interval: str, asset: str, df: pd.DataFrame) -> int:
    """Store completed candles. Re-inserting the same closed candle is a no-op in effect."""
    if df is None or not len(df):
        return 0
    cols = [c for c in CANDLE_COLS if c in df.columns]
    rows = [(source, interval, asset, int(ts), *[None if pd.isna(v) else float(v) for v in vals])
            for ts, *vals in df[["ts", *cols]].itertuples(index=False, name=None)]
    sql = (f"INSERT OR REPLACE INTO candles (source, interval, asset, ts, {', '.join(cols)}) "
           f"VALUES ({', '.join('?' * (4 + len(cols)))})")
    with session(path, SCHEMA_MARKET) as con:
        con.execute("BEGIN")
        con.executemany(sql, rows)
        con.execute("COMMIT")
    return len(rows)


def load_candles(path: Path, source: str, interval: str, asset: str,
                 start_ms: int | None = None, end_ms: int | None = None) -> pd.DataFrame:
    q = "SELECT ts, " + ", ".join(CANDLE_COLS) + " FROM candles WHERE source=? AND interval=? AND asset=?"
    args: list = [source, interval, asset]
    if start_ms is not None:
        q += " AND ts >= ?"; args.append(int(start_ms))
    if end_ms is not None:
        q += " AND ts < ?"; args.append(int(end_ms))
    with session(path, SCHEMA_MARKET) as con:
        df = pd.read_sql_query(q + " ORDER BY ts", con, params=args)
    return df.astype({"ts": "int64", **{c: "float64" for c in CANDLE_COLS}})


# ----------------------------------------------------------------------------- snapshot mirror
def sync_jsonl(path: Path, kind: str, files: list[Path]) -> int:
    """Import lines appended to `files` since the last sync (tracked by byte offset). Only complete
    lines are imported, so a line being written right now is picked up next time."""
    added = 0
    with session(path, SCHEMA_MARKET) as con:
        for f in files:
            row = con.execute("SELECT byte_offset, lines FROM sync_offsets WHERE kind=? AND file=?",
                              (kind, f.name)).fetchone()
            off, n = row if row else (0, 0)
            size = f.stat().st_size
            if size < off:
                raise RuntimeError(f"{f} shrank since the last sync; the JSONL source must be append-only")
            if size == off:
                continue
            with open(f, "rb") as fh:
                fh.seek(off)
                chunk = fh.read(size - off)
            end = chunk.rfind(b"\n") + 1                    # complete lines only
            if end == 0:
                continue
            batch = []
            for raw in chunk[:end].splitlines():
                n += 1
                if not raw.strip():
                    continue
                rec = json.loads(raw)
                batch.append((kind, int(rec["ts"]), str(rec.get("asset", "")), f.name, n, raw.decode("utf-8")))
            con.execute("BEGIN")
            con.executemany("INSERT OR IGNORE INTO snapshots (kind, ts, asset, file, line, payload) "
                            "VALUES (?, ?, ?, ?, ?, ?)", batch)
            con.execute("INSERT OR REPLACE INTO sync_offsets (kind, file, byte_offset, lines) VALUES (?, ?, ?, ?)",
                        (kind, f.name, off + end, n))
            con.execute("COMMIT")
            added += len(batch)
    return added


def load_snapshots(path: Path, kind: str, since_ms: int | None = None) -> pd.DataFrame:
    """Rows in file/line order — the same order as reading the JSONL files day by day."""
    q, args = "SELECT payload FROM snapshots WHERE kind=?", [kind]
    if since_ms is not None:
        q += " AND ts >= ?"; args.append(int(since_ms))
    with session(path, SCHEMA_MARKET) as con:
        rows = con.execute(q + " ORDER BY file, line", args).fetchall()
    if not rows:
        return pd.DataFrame()
    recs = [json.loads(r[0]) for r in rows]
    cols = list(dict.fromkeys(k for rec in recs for k in rec))      # first appearance, as when reading the files
    return pd.DataFrame.from_records(recs, columns=cols)


def store_status(path: Path) -> dict:
    if not path.exists():
        return {"exists": False}
    with session(path, SCHEMA_MARKET) as con:
        snaps = con.execute("SELECT kind, COUNT(*), MIN(ts), MAX(ts) FROM snapshots GROUP BY kind").fetchall()
        cand = con.execute("SELECT source, interval, asset, COUNT(*), MIN(ts), MAX(ts) FROM candles "
                           "GROUP BY source, interval, asset").fetchall()
    return {"exists": True, "bytes": path.stat().st_size,
            "snapshots": [{"kind": k, "rows": n, "first_ts": a, "last_ts": b} for k, n, a, b in snaps],
            "candles": [{"source": s, "interval": i, "asset": a, "rows": n, "first_ts": x, "last_ts": y}
                        for s, i, a, n, x, y in cand]}
