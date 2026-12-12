"""Export a read-only snapshot of the dashboard's data for the static GitHub Pages build.

Reads the running local API with GET requests only (the same calls the dashboard makes) and
writes one JSON file per call into <out>/snapshot/. Nothing is computed or changed here, and no
control endpoint is called. Local file-system paths are replaced by "<local>".

    python frontend/scripts/export_snapshot.py frontend/out [--api http://127.0.0.1:8000]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

STUDIES = ["007", "004", "003", "002"]          # the Research tab's selector
PATH_RE = re.compile(r"[A-Za-z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)[^\"'\s]*")


def snapshot_file(path: str) -> str:
    """Must match snapshotFile() in frontend/lib/api.ts."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", re.sub(r"^/api/", "", path)) + ".json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    dest = Path(a.out) / "snapshot"
    dest.mkdir(parents=True, exist_ok=True)
    taken = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    written, skipped = 0, []

    def get(path: str):
        nonlocal written
        try:
            with urllib.request.urlopen(a.api + path, timeout=120) as r:
                text = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            skipped.append(f"{path} (HTTP {e.code})")
            return None
        text = PATH_RE.sub("<local>", text)
        data = json.loads(text)
        if path == "/api/health":
            data["snapshot_taken"] = taken
        (dest / snapshot_file(path)).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        written += 1
        return data

    for p in ["/api/health", "/api/engines", "/api/data/datasets", "/api/overview", "/api/events?after=0",
              "/api/paper?decisions=150", "/api/liquidity?hours=24", "/api/strategies", "/api/risk",
              "/api/radar", "/api/scanner", "/api/evolve", "/api/evolve/analyze/paper"]:
        get(p)

    ds = get("/api/data/datasets") or {}
    for asset in (ds.get("manifest") or {}).get("assets", {}):
        get(f"/api/memory/snapshot?asset={asset}")

    ag = get("/api/agents") or {}
    for d in ag.get("drafts", []):
        get(f"/api/agents/drafts/{urllib.parse.quote(d['name'])}")

    for sid in STUDIES:
        get(f"/api/studies/{sid}")

    runs = (get("/api/backtests") or {}).get("runs", [])
    for r in runs:
        rid = r["run_id"]
        run = get(f"/api/backtests/{rid}") or {}
        for split in (run.get("results") or {}):
            get(f"/api/backtests/{rid}/trades?split={split}")
        get(f"/api/backtests/{rid}/decisions?split=val&limit=80")
        if r.get("kind") != "SYNTHETIC":
            get(f"/api/evolve/analyze/{rid}")

    leftover = [f.name for f in dest.iterdir() if PATH_RE.search(f.read_text(encoding="utf-8"))]
    print(f"snapshot {taken}: {written} files, {sum(f.stat().st_size for f in dest.iterdir()) / 1e6:.1f} MB")
    for s in skipped:
        print("  skipped", s)
    if leftover:
        print("local paths left in:", leftover)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
