"""Backend event log: every event shown in the dashboard's intelligence network comes from here."""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from pathlib import Path

from .config import ROOT

STATE_DIR = ROOT / "state"
_LOCK = threading.Lock()
_BUFFER: deque = deque(maxlen=2000)
_SEQ = 0


def _path() -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / "events.jsonl"


def emit(engine: str, kind: str, message: str, **data) -> dict:
    global _SEQ
    with _LOCK:
        _SEQ += 1
        ev = {"seq": _SEQ, "ts": time.time(), "engine": engine, "kind": kind, "message": message, "data": data}
        _BUFFER.append(ev)
        try:
            with open(_path(), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, default=str) + "\n")
        except OSError:
            pass
    return ev


def recent(after_seq: int = 0, limit: int = 200) -> list[dict]:
    with _LOCK:
        if not _BUFFER:
            _load_tail()
        return [e for e in _BUFFER if e["seq"] > after_seq][-limit:]


def _load_tail() -> None:
    """On startup, replay the tail of the persisted log so history survives restarts."""
    global _SEQ
    p = STATE_DIR / "events.jsonl"
    if not p.exists():
        return
    lines = p.read_text(encoding="utf-8").splitlines()[-500:]
    for i, line in enumerate(lines):
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        _SEQ += 1
        ev["seq"] = _SEQ
        _BUFFER.append(ev)
