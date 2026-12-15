"""Automatic GitHub Pages snapshot sync (option A in PUBLIC_SNAPSHOT_REPORT.md).

    python -m cit.pages_sync set-token      # once: store a fine-grained token (typed by the owner, never shown)
    python -m cit.pages_sync run [--dry-run]
    python -m cit.pages_sync status | install | uninstall | forget-token

`run` checks that the local API answers, builds the snapshot with `frontend/scripts/build_snapshot.py`
(isolated build, GET-only export, review pages, privacy scan) into `state/pages/site`, verifies the core
files, and publishes it to `gh-pages` as ONE fresh commit (no history, so the branch does not grow). Any
failure publishes nothing: the previous snapshot stays online with its own timestamp.

Security:
- The token is a fine-grained GitHub token limited to this repository (Contents: read and write). It
  lives in Windows Credential Manager under TARGET and reaches git only through a credential helper
  (never on a command line, in a file or in the log). Classic tokens are refused: they reach every repo.
- Git's other credential helpers (e.g. the GitHub CLI login) are switched off for the push.
- Nothing here talks to the paper loop, GUARDIAN or any trading code; the API is only read (GET).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "state" / "pages"
SITE = PAGES / "site"
REPO_DIR = PAGES / "repo.git"
LOG = PAGES / "sync.log"
LAST = PAGES / "last.json"
OWNER_REPO = "mlacelleconstruction-png/crypto-intelligence-terminal"
REMOTE = f"https://github.com/{OWNER_REPO}.git"
BRANCH = "refs/heads/gh-pages"
AUTHOR = ("CIT snapshot sync", "282403328+mlacelleconstruction-png@users.noreply.github.com")
TARGET = "CIT pages sync (GitHub fine-grained token)"
TASK = "CIT public snapshot sync"
INTERVAL_HOURS = 3
API = "http://127.0.0.1:8000"
CORE = ["index.html", "paper/index.html", "backtest/index.html", "research/index.html", "risk/index.html",
        "review/index.html", "snapshot/health.json", "snapshot/overview.json",
        "snapshot/paper_decisions_150.json", "snapshot/backtests.json", "snapshot/events_after_0.json",
        "snapshot/risk.json", "snapshot/engines.json"]
MIN_FILE_SHARE = 0.9     # refuse a snapshot with < 90% of the data files of the last published one


# -- Windows Credential Manager (generic credential) ---------------------------------------------
def _advapi():
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    return ctypes, CREDENTIAL, ctypes.WinDLL("advapi32", use_last_error=True)


def read_token() -> str | None:
    if os.name != "nt":
        return None
    ctypes, CREDENTIAL, adv = _advapi()
    p = ctypes.POINTER(CREDENTIAL)()
    if not adv.CredReadW(TARGET, 1, 0, ctypes.byref(p)):
        return None
    try:
        c = p.contents
        return bytes(c.CredentialBlob[:c.CredentialBlobSize]).decode("utf-8")
    finally:
        adv.CredFree(p)


def write_token(token: str) -> None:
    ctypes, CREDENTIAL, adv = _advapi()
    blob = token.encode("utf-8")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    c = CREDENTIAL(Type=1, TargetName=TARGET, CredentialBlobSize=len(blob),
                   CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)), Persist=2,
                   UserName="x-access-token", Comment="Pushes the CIT public snapshot to gh-pages only")
    if not adv.CredWriteW(ctypes.byref(c), 0):
        raise SystemExit(f"could not store the token (Windows error {ctypes.get_last_error()})")


def delete_token() -> bool:
    ctypes, _, adv = _advapi()
    return bool(adv.CredDeleteW(TARGET, 1, 0))


def check_token(token: str) -> str:
    """'' if the token is a fine-grained token that can push to this repo, else the reason it is refused."""
    if not token.startswith("github_pat_"):
        return "not a fine-grained token (they start with github_pat_); classic tokens reach every repository"
    req = urllib.request.Request(f"https://api.github.com/repos/{OWNER_REPO}",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            perms = json.loads(r.read().decode()).get("permissions") or {}
    except urllib.error.HTTPError as e:
        return f"GitHub rejected the token for this repository (HTTP {e.code})"
    except urllib.error.URLError as e:
        return f"could not reach GitHub ({e.reason})"
    if not perms.get("push"):
        return "the token cannot write to this repository (give it Contents: read and write)"
    return ""


# -- run ------------------------------------------------------------------------------------------
def _log(msg: str) -> None:
    PAGES.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def _record(ok: bool, msg: str, **extra) -> None:
    PAGES.mkdir(parents=True, exist_ok=True)
    LAST.write_text(json.dumps({"ok": ok, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "message": msg, **extra}, indent=1))


def api_ok(api: str = API) -> bool:
    try:
        with urllib.request.urlopen(api + "/api/health", timeout=10) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception:
        return False


def verify_site(site: Path) -> str:
    missing = [p for p in CORE if not (site / p).exists()]
    if missing:
        return f"core files missing: {missing}"
    health = json.loads((site / "snapshot" / "health.json").read_text(encoding="utf-8"))
    if not health.get("ok") or not health.get("snapshot_taken"):
        return "health.json has no ok flag or no snapshot time"
    return ""


def _git(*args: str, env: dict | None = None, cwd: Path | None = None) -> str:
    git = shutil.which("git") or "git"
    r = subprocess.run([git, "--git-dir", str(REPO_DIR), *args], capture_output=True, text=True,
                       env=env, cwd=cwd, timeout=600)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[-400:]}")
    return r.stdout.strip()


def _helper() -> str:
    """Credential helper command: this module's `credential` subcommand, run by the same Python."""
    exe = Path(sys.executable).with_name("python.exe")
    exe = exe if exe.exists() else Path(sys.executable)
    return f"!\"{exe.as_posix()}\" -m cit.pages_sync credential"


def _carry_static(old: str, auth: list[str], env: dict) -> None:
    """Keep the previous publish's `_next/static` files that the new build no longer has.

    GitHub Pages lets browsers cache HTML for 10 minutes; a cached page still asks for the
    script files of its own build. Their names are content hashes, so old ones never clash
    with new ones. Without them a visitor's reload just after a publish fails (ChunkLoadError).
    """
    _git(*auth, "fetch", "-q", "--no-tags", REMOTE, f"+{BRANCH}:refs/prev", env=env)
    have = set(_git("ls-files", "--", "_next/static", env=env).splitlines())
    prev = _git("ls-tree", "-r", "--full-tree", "refs/prev", "--", "_next/static", env=env).splitlines()
    missing = [line for line in prev if line.split("\t", 1)[1] not in have]
    if missing:
        subprocess.run([shutil.which("git") or "git", "--git-dir", str(REPO_DIR), "update-index", "--index-info"],
                       input=("\n".join(missing) + "\n").encode(), env=env, check=True, timeout=120)  # bytes: no CRLF


def publish(site: Path, taken: str) -> str:
    if not REPO_DIR.exists():
        subprocess.run([shutil.which("git") or "git", "init", "--bare", "-q", str(REPO_DIR)], check=True)
    (site / ".nojekyll").touch()
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "PYTHONPATH": str(ROOT / "backend"),
           "GIT_INDEX_FILE": str(PAGES / "index.tmp"), "GIT_AUTHOR_NAME": AUTHOR[0], "GIT_AUTHOR_EMAIL": AUTHOR[1],
           "GIT_COMMITTER_NAME": AUTHOR[0], "GIT_COMMITTER_EMAIL": AUTHOR[1]}
    auth = ["-c", "credential.helper=", "-c", f"credential.helper={_helper()}", "-c", "credential.useHttpPath=false"]
    Path(env["GIT_INDEX_FILE"]).unlink(missing_ok=True)
    _git("--work-tree", str(site), "add", "-A", ".", env=env, cwd=site)
    old = _git(*auth, "ls-remote", REMOTE, BRANCH, env=env).split("\t")[0]
    if old:
        _carry_static(old, auth, env)
    tree = _git("write-tree", env=env)
    commit = _git("commit-tree", tree, "-m", f"Snapshot {taken} (automatic sync)", env=env)
    # One fresh commit replaces the branch; the lease refuses if someone else pushed meanwhile.
    _git(*auth, "push", "-q", f"--force-with-lease={BRANCH}:{old}", REMOTE, f"{commit}:{BRANCH}", env=env)
    Path(env["GIT_INDEX_FILE"]).unlink(missing_ok=True)
    return commit


def _published_files() -> int:
    """Data-file count of the last successfully published snapshot (0 if none recorded)."""
    try:
        return int(json.loads((PAGES / "published.json").read_text())["files"])
    except (OSError, ValueError, KeyError):
        return 0


def run(dry_run: bool = False) -> int:
    token = read_token()
    if not token and not dry_run:
        msg = "no token stored (run: python -m cit.pages_sync set-token); nothing published"
        _log(msg); _record(False, msg)
        return 1
    if not api_ok():
        msg = f"local API not answering at {API}; nothing published (previous snapshot stays online)"
        _log(msg); _record(False, msg)
        return 1
    _log("building snapshot" + (" (dry run)" if dry_run else ""))
    r = subprocess.run([sys.executable, str(ROOT / "frontend" / "scripts" / "build_snapshot.py"), str(SITE)],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=1800)
    if r.returncode:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        msg = f"build or privacy scan failed (exit {r.returncode}); nothing published: {' | '.join(tail)}"
        _log(msg); _record(False, msg)
        return 1
    bad = verify_site(SITE)
    if bad:
        msg = f"snapshot check failed ({bad}); nothing published"
        _log(msg); _record(False, msg)
        return 1
    taken = json.loads((SITE / "snapshot" / "health.json").read_text(encoding="utf-8"))["snapshot_taken"]
    files = sum(1 for _ in (SITE / "snapshot").glob("*.json"))
    before = _published_files()
    if before and files < MIN_FILE_SHARE * before:
        msg = f"snapshot has {files} data files vs {before} last published (API partly failing?); nothing published"
        _log(msg); _record(False, msg)
        return 1
    if dry_run:
        msg = f"dry run OK: snapshot {taken}, {files} data files, not published"
        _log(msg); _record(True, msg, snapshot_taken=taken, published=False)
        return 0
    bad = check_token(token)
    if bad:
        msg = f"stored token refused ({bad}); nothing published"
        _log(msg); _record(False, msg)
        return 1
    try:
        commit = publish(SITE, taken)
    except Exception as e:
        msg = f"push failed ({e}); nothing published"
        _log(msg); _record(False, msg)
        return 1
    (PAGES / "published.json").write_text(json.dumps({"files": files, "snapshot_taken": taken, "commit": commit}))
    msg = f"published snapshot {taken} ({files} data files) as gh-pages {commit[:7]}"
    _log(msg); _record(True, msg, snapshot_taken=taken, published=True, commit=commit)
    return 0


def credential(op: str) -> None:
    """git credential-helper protocol; answers only 'get' for github.com."""
    if op != "get":
        return
    req = dict(line.split("=", 1) for line in sys.stdin.read().splitlines() if "=" in line)
    tok = read_token()
    if req.get("host") == "github.com" and tok:
        sys.stdout.write(f"username=x-access-token\npassword={tok}\n")


# -- scheduled task -------------------------------------------------------------------------------
def task_xml() -> str:
    from .watchdog import _user
    exe = Path(sys.executable).with_name("pythonw.exe")
    exe = exe if exe.exists() else Path(sys.executable)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Every {INTERVAL_HOURS} h: rebuild the CIT read-only public snapshot and publish it to GitHub Pages (gh-pages). Publishes nothing if the API is down or a check fails. See backend/cit/pages_sync.py.</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>2026-12-14T00:15:00</StartBoundary>
      <Repetition><Interval>PT{INTERVAL_HOURS}H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition></TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{_user()}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>true</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>true</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT40M</ExecutionTimeLimit>
    <Priority>8</Priority>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>"{exe}"</Command><Arguments>-m cit.pages_sync run</Arguments><WorkingDirectory>{ROOT / 'backend'}</WorkingDirectory></Exec>
  </Actions>
</Task>"""


def install() -> None:
    xml = PAGES / "sync_task.xml"
    PAGES.mkdir(parents=True, exist_ok=True)
    xml.write_text(task_xml(), encoding="utf-16")
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK, "/XML", str(xml), "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)
    if r.returncode:
        raise SystemExit(r.returncode)


def uninstall() -> None:
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)


def status() -> None:
    r = subprocess.run(["schtasks", "/Query", "/TN", TASK, "/V", "/FO", "LIST"], capture_output=True, text=True)
    task = {k.strip(): v.strip() for k, v in (l.split(":", 1) for l in r.stdout.splitlines() if ":" in l)}
    print("scheduled task:", f"installed, every {INTERVAL_HOURS} h on mains power; next run {task.get('Next Run Time', '?')}"
          if r.returncode == 0 else "not installed (python -m cit.pages_sync install)")
    print("token:", "stored in Windows Credential Manager" if read_token() else "not stored (python -m cit.pages_sync set-token)")
    last = json.loads(LAST.read_text()) if LAST.exists() else None
    print("last run:", f"{last['at']} {'OK' if last['ok'] else 'FAILED'}: {last['message']}" if last else "never")


def set_token() -> None:
    print("Paste a fine-grained GitHub token limited to", OWNER_REPO, "with Contents: read and write.")
    print("(Input is hidden. The token is stored in Windows Credential Manager, never in a file.)")
    tok = getpass.getpass("token: ").strip()
    bad = check_token(tok)
    if bad:
        raise SystemExit(f"not stored: {bad}")
    write_token(tok)
    print("stored; GitHub confirms it can update", OWNER_REPO)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.pages_sync")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--dry-run", action="store_true")
    for name in ["status", "install", "uninstall", "set-token", "forget-token"]:
        sub.add_parser(name)
    c = sub.add_parser("credential"); c.add_argument("op")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        raise SystemExit(run(a.dry_run))
    if a.cmd == "credential":
        return credential(a.op)
    if a.cmd == "forget-token":
        print("removed" if delete_token() else "no token was stored")
        return
    {"status": status, "install": install, "uninstall": uninstall, "set-token": set_token}[a.cmd]()


if __name__ == "__main__":
    main()
