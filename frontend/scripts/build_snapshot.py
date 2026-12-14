"""Build the read-only GitHub Pages snapshot in an isolated copy of the frontend.

    python frontend/scripts/build_snapshot.py <out_dir> [--api http://127.0.0.1:8000]

Steps: export the API data once (export_snapshot.py, GET only) into a temporary folder; copy the
frontend sources (not node_modules/.next) there and link node_modules; run `next build` in snapshot
mode with CIT_SEED_DIR pointing at the export, so every section's page is pre-rendered with the
snapshot's real values (readable without JavaScript); copy the static export and the same JSON to
<out_dir>; build the plain review pages (build_review.py); scan the result for private data.

Why isolated: `next build` writes production files into `frontend/.next` even with a custom distDir,
which breaks a running `next dev` (seen 2026-12-14: 404s for every chunk until the dev server was
restarted). Building in a copy leaves the dev server's `.next` untouched.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1]
NODE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs-portable" / "node-v26.14.0-win-x64"
BASE_PATH = "/crypto-intelligence-terminal"
COPY = ["app", "components", "lib", "public", "next.config.mjs", "package.json", "tsconfig.json",
        "postcss.config.mjs", "postcss.config.js", "tailwind.config.ts", "tailwind.config.js", "next-env.d.ts", "types.d.ts"]
# Anything that looks like the owner's e-mail, a local user path or a secret must not be published.
PRIVATE = re.compile(r"gmail\.com|[A-Za-z]:[\\/]+Users[\\/]|BEGIN [A-Z ]*PRIVATE KEY|api[_-]?secret", re.I)


def _run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def link_dir(link: Path, target: Path) -> None:
    if os.name == "nt":   # a directory junction needs no admin rights
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def unlink_dir(link: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "rmdir", str(link)], check=True, capture_output=True)   # removes the junction only
    else:
        link.unlink()


def build_static(out: Path, api: str) -> None:
    node = NODE_DIR / "node.exe" if os.name == "nt" else Path(shutil.which("node") or "node")
    next_bin = FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next"
    with tempfile.TemporaryDirectory(prefix="cit-snapshot-") as tmp:
        export = Path(tmp) / "export"
        _run([sys.executable, str(FRONTEND / "scripts" / "export_snapshot.py"), str(export), "--api", api], cwd=FRONTEND)
        env = {**os.environ, "NEXT_PUBLIC_CIT_SNAPSHOT": "1", "NEXT_PUBLIC_CIT_BASE_PATH": BASE_PATH,
               "NEXT_TELEMETRY_DISABLED": "1", "CIT_SEED_DIR": str(export / "snapshot")}
        work = Path(tmp) / "frontend"
        work.mkdir()
        for name in COPY:
            src = FRONTEND / name
            if src.is_dir():
                shutil.copytree(src, work / name)
            elif src.exists():
                shutil.copy2(src, work / name)
        link_dir(work / "node_modules", FRONTEND / "node_modules")
        try:
            _run([str(node), str(next_bin), "build"], cwd=work, env=env)
            built = work / ".next-snapshot"
            if not (built / "index.html").exists():
                raise SystemExit("static export missing: no index.html in the isolated build")
            if out.exists():
                shutil.rmtree(out)
            shutil.copytree(built, out)
            shutil.copytree(export / "snapshot", out / "snapshot")   # the same files the pages were rendered from
        finally:
            unlink_dir(work / "node_modules")       # never let cleanup follow the link into the real node_modules


def privacy_scan(out: Path) -> list[str]:
    hits = []
    pages = [p for p in [*out.rglob("*.html"), *out.rglob("*.txt")] if "_next" not in p.parts]
    for p in list((out / "snapshot").glob("*.json")) + pages:
        if PRIVATE.search(p.read_text(encoding="utf-8", errors="ignore")):
            hits.append(str(p.relative_to(out)))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if FRONTEND / ".next" in [out, *out.parents]:
        raise SystemExit("refusing to write into frontend/.next (the dev server's folder)")
    build_static(out, a.api)
    _run([sys.executable, str(FRONTEND / "scripts" / "build_review.py"), str(out)], cwd=FRONTEND)
    hits = privacy_scan(out)
    if hits:
        print("PRIVATE DATA FOUND, do not publish:", hits, file=sys.stderr)
        return 2
    print(f"snapshot ready in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
