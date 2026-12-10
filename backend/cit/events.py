"""Backend event log: every event shown in the dashboard's intelligence network comes from here.

Stored in SQLite (`state/cit.db`, WAL mode) so that events emitted by the separate paper-loop
process are visible to the API immediately; `seq` is a database-wide increasing id. The previous
`state/events.jsonl` log is imported once, in order, when the database is first created, and is
no longer written.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from . import db
from .config import ROOT

STATE_DIR = ROOT / "state"
_LOCK = threading.Lock()
_CON: dict[Path, sqlite3.Connection] = {}


def _db_path() -> Path:
    return Path(STATE_DIR) / "cit.db"


def _con() -> sqlite3.Connection:
    path = _db_path()
    con = _CON.get(path)
    if con is None:
        fresh = not path.exists()
        con = db.connect(path, db.SCHEMA_EVENTS)
        con.close()
        con = sqlite3.connect(path, timeout=10.0, isolation_level=None, check_same_thread=False)
        con.execute("PRAGMA busy_timeout=10000")
        if fresh:
            _import_legacy(con)
        _CON[path] = con
    return con


def _import_legacy(con: sqlite3.Connection) -> None:
    old = Path(STATE_DIR) / "events.jsonl"
    if not old.exists() or con.execute("SELECT COUNT(*) FROM events").fetchone()[0]:
        return
    rows = []
    for line in old.read_text(encoding="utf-8").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        rows.append((float(ev.get("ts", 0)), ev.get("engine", ""), ev.get("kind", ""), ev.get("message", ""),
                     json.dumps(ev.get("data", {}), default=str)))
    con.execute("BEGIN")
    con.executemany("INSERT INTO events (ts, engine, kind, message, data) VALUES (?, ?, ?, ?, ?)", rows)
    con.execute("COMMIT")


def _row(r) -> dict:
    return {"seq": r[0], "ts": r[1], "engine": r[2], "kind": r[3], "message": r[4], "data": json.loads(r[5])}


def emit(engine: str, kind: str, message: str, **data) -> dict:
    ev = {"ts": time.time(), "engine": engine, "kind": kind, "message": message, "data": data}
    with _LOCK:
        try:
            cur = _con().execute("INSERT INTO events (ts, engine, kind, message, data) VALUES (?, ?, ?, ?, ?)",
                                 (ev["ts"], engine, kind, message, json.dumps(data, default=str)))
            ev["seq"] = cur.lastrowid
        except sqlite3.Error:
            ev["seq"] = None                       # logging must never break the caller
    return ev


def recent(after_seq: int = 0, limit: int = 200) -> list[dict]:
    """Events with seq > after_seq, oldest first, at most the newest `limit` of them."""
    with _LOCK:
        rows = _con().execute("SELECT seq, ts, engine, kind, message, data FROM events WHERE seq > ? "
                              "ORDER BY seq DESC LIMIT ?", (int(after_seq), int(limit))).fetchall()
    return [_row(r) for r in reversed(rows)]
