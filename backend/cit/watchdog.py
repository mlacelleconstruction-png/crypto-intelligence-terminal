"""Paper-loop watchdog: restart data collection after a crash, reboot or log-off — never after a
deliberate stop, and never as a second copy.

    python -m cit.watchdog check      # decide and act once (what the scheduled task runs)
    python -m cit.watchdog status     # decide only, print the reason, change nothing
    python -m cit.watchdog install    # register the Windows scheduled task (logon, wake, every 10 min)
    python -m cit.watchdog uninstall  # remove it

Rule (all must hold to restart):
  1. state/paper/runner.json exists and its last state is "running". The loop writes "stopped"
     when it is stopped on purpose (dashboard Stop, stop.flag, Ctrl+C), so a deliberate stop is
     respected. A loop that crashed, or a PC that rebooted, leaves "running" behind.
  2. its heartbeat is older than 3 minutes;
  3. no `python -m cit.live` process is running (two loops would duplicate study snapshots).
It only starts the same public-data paper loop the dashboard starts. No orders, no keys.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .config import ROOT

PAPER = ROOT / "state" / "paper"
STALE_S = 180
TASK = "CIT paper-loop watchdog"


def loop_processes() -> list[int]:
    """PIDs of running `python[w] -m cit.live` processes (exact argv match)."""
    try:
        import psutil
    except ImportError:                                   # cannot prove there is none: never start
        return [-1]
    out = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = p.info["cmdline"] or []
        except Exception:
            continue
        if any(a == "-m" and b == "cit.live" for a, b in zip(cmd, cmd[1:])):
            out.append(p.info["pid"])
    return out


def decide(runner: dict | None, now_ms: int, procs: list[int]) -> tuple[bool, str]:
    """Pure decision: (restart?, reason)."""
    if runner is None:
        return False, "never started (no runner.json): nothing to restore"
    if runner.get("state") != "running":
        return False, f"last state is {runner.get('state')!r} (a deliberate stop is respected)"
    if procs:
        return False, f"loop process running (pid {procs[0]})"
    age = (now_ms - int(runner.get("updated_ms", 0))) / 1000
    if age <= STALE_S:
        return False, f"heartbeat {age:.0f} s old: loop is starting or just exited"
    return True, f"last state 'running' but no loop process and heartbeat {age / 60:.0f} min old"


def _log(msg: str) -> None:
    PAPER.mkdir(parents=True, exist_ok=True)
    with open(PAPER / "watchdog.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")


def _pythonw() -> Path:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.exists() else exe


def spawn_detached(args: list[str], cwd: Path) -> None:
    """Start a process whose parent is the WMI service, as the dashboard's Start does. Under Task
    Scheduler a plain child runs inside the task's job object (which refuses CREATE_BREAKAWAY_FROM_JOB,
    2026-12-11) and could be ended with the task; a WMI-created process is independent of both."""
    if os.name != "nt":
        subprocess.Popen(args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return
    cmdline = subprocess.list2cmdline(args)
    ps = ("$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          f"@{{CommandLine='{cmdline.replace(chr(39), chr(39) * 2)}'; CurrentDirectory='{str(cwd).replace(chr(39), chr(39) * 2)}'}}; "
          "exit $r.ReturnValue")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=60, creationflags=0x08000000)  # CREATE_NO_WINDOW
    if r.returncode != 0:
        raise RuntimeError(f"WMI process create failed (code {r.returncode}): {r.stderr[:200]}")


def start_loop() -> None:
    """Start the loop detached, exactly as the dashboard does (pythonw via WMI, same log)."""
    spawn_detached([str(_pythonw()), "-m", "cit.live", "--log", str(PAPER / "runner.log")], ROOT / "backend")


def check(act: bool = True) -> tuple[bool, str]:
    p = PAPER / "runner.json"
    try:
        runner = json.loads(p.read_text()) if p.exists() else None
    except (OSError, ValueError):
        return False, "runner.json unreadable right now (being written); try next time"
    restart, why = decide(runner, int(time.time() * 1000), loop_processes())
    if act and restart:
        try:
            start_loop()
        except Exception as e:                            # leave a trace; the next run tries again
            _log(f"RESTART FAILED ({type(e).__name__}: {e}); reason was: {why}")
            raise
        _log(f"RESTARTED paper loop: {why}")
        try:
            from . import events
            events.emit("STRATEGY_LAB", "watchdog_restart", f"Watchdog restarted the paper loop: {why}", data_kind="PAPER")
        except Exception:
            pass
    return restart, why


# -- Windows scheduled task -----------------------------------------------------------------------
def _user() -> str:
    """DOMAIN\\user of the current account: a logon trigger for 'any user' would need admin rights."""
    return f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")


def task_xml() -> str:
    user = _user()
    exe = Path(sys.executable).with_name("pythonw.exe")
    exe = exe if exe.exists() else Path(sys.executable)
    wake = ("&lt;QueryList&gt;&lt;Query Id='0' Path='System'&gt;&lt;Select Path='System'&gt;"
            "*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]"
            "&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Restarts the CIT public-data paper loop after a crash, reboot or log-off (never after a deliberate stop). See backend/cit/watchdog.py.</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT1M</Delay></LogonTrigger>
    <EventTrigger><Enabled>true</Enabled><Delay>PT1M</Delay><Subscription>{wake}</Subscription></EventTrigger>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>2026-12-11T00:00:00</StartBoundary>
      <Repetition><Interval>PT10M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition></TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>"{exe}"</Command><Arguments>-m cit.watchdog check</Arguments><WorkingDirectory>{ROOT / 'backend'}</WorkingDirectory></Exec>
  </Actions>
</Task>"""


def install() -> None:
    xml = PAPER / "watchdog_task.xml"
    PAPER.mkdir(parents=True, exist_ok=True)
    xml.write_text(task_xml(), encoding="utf-16")
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK, "/XML", str(xml), "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)
    if r.returncode:
        raise SystemExit(r.returncode)


def uninstall() -> None:
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.watchdog")
    ap.add_argument("cmd", choices=["check", "status", "install", "uninstall", "probe"])
    a = ap.parse_args(argv)
    if a.cmd in ("check", "status"):
        restart, why = check(act=a.cmd == "check")
        print(("RESTART: " if restart else "no action: ") + why)
    elif a.cmd == "probe":                                 # launch a harmless 90 s sleeper the same way
        try:
            spawn_detached([str(_pythonw()), "-c", "import time; time.sleep(90)  # cit-watchdog-probe"], ROOT / "backend")
            _log("PROBE launched a detached test process")
        except Exception as e:
            _log(f"PROBE FAILED ({type(e).__name__}: {e})")
            raise
    elif a.cmd == "install":
        install()
    else:
        uninstall()


if __name__ == "__main__":
    main()
