"""Runs the analyses of studies 005 and 006 by themselves once their shared data window has closed.

    python -m cit.study_timer run        # what the scheduled task runs: analyse what is due, otherwise do nothing
    python -m cit.study_timer status     # decide only, print the reason, change nothing
    python -m cit.study_timer install    # register the Windows scheduled task
    python -m cit.study_timer uninstall  # remove it

The task starts on 2026-12-25 at 00:30 local time and repeats every hour until 2027-01-10, then Windows
deletes it. The repeats matter only if the PC was off, the exchange could not be reached, or the window
closes late (the protocols allow up to 2027-01-08); once both results exist every run does nothing.

Order: 005 first, then 006, whose cost hurdle is study 005's result. If 005 fails, 006 is not tried.

It adds no rule of its own: each `analyze` still refuses an open window and a second run, 006 still
refuses to run before 005 has reported and never reads its sealed test split, and nothing here computes
a statistic or logs a figure. A failed attempt leaves no results behind (they are written last), so
trying again an hour later is still the study's one run.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from . import study005, study006
from .config import ROOT
from .watchdog import _user

STATE = ROOT / "state" / "studies"
TASK = "CIT studies 005 and 006 analysis"
START_LOCAL = "2026-12-25T00:30:00"
END_LOCAL = "2027-01-10T00:00:00"                # after the forced close at 2027-01-08 00:00 UTC
STUDIES = {"005": study005, "006": study006}     # in the order they must run


def _log(msg: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "study_timer.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")


def _lock():
    """Held while a run works, so two runs cannot overlap; Windows frees it if the process dies."""
    STATE.mkdir(parents=True, exist_ok=True)
    fh = open(STATE / "study_timer.lock", "a+b")
    try:
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:                              # not Windows: the once-only save still protects
        pass
    except OSError:
        fh.close()
        return None
    return fh


def to_do() -> list[str]:
    """Studies without results yet, in the order they must run."""
    return [n for n, m in STUDIES.items() if not (m.OUT / "results.json").exists()]


def decide(todo: list[str], window: dict | None) -> tuple[list[str], str]:
    """Pure decision: (studies to analyse now, reason)."""
    if not todo:
        return [], "studies 005 and 006 already have their results; each is run once only"
    if not window or not window.get("complete"):
        w = window or {}
        fewest = min(w.get("snapshots_per_asset", {}).values(), default=0)
        return [], (f"window still open ({w.get('days_elapsed', 0)} of >= {study005.MIN_DAYS} days, "
                    f"fewest snapshots {fewest} of {study005.MIN_SNAPSHOTS})")
    return todo, f"window closed; to analyse: {', then '.join(todo)}"


def check() -> tuple[list[str], str]:
    todo = to_do()
    return decide(todo, study005.status()["window"] if todo else None)     # 006 uses the same window


def _emit(engine: str, kind: str, message: str, data_kind: str) -> None:
    try:
        from . import events
        events.emit(engine, kind, message, data_kind=data_kind)
    except Exception:                                # a dashboard message must never break the run
        pass


def _announce(n: str, res: dict) -> None:
    msg = {"005": "Study 005 (measured trading costs) has been analysed: {label}. Verdicts are on the Paper tab.",
           "006": "Study 006 (order-book imbalance) has been analysed: {label}. All three success criteria passed: {ok}. "
                  "Its test split stays sealed."}[n]
    _emit("LIQUIDITY" if n == "005" else "ORDER_FLOW", f"study_{n}_done",
          msg.format(label=res["label"], ok="yes" if res.get("all_pass") else "no"), "LIVE_PUBLIC_DATA")


def run() -> int:
    lock = _lock()
    if lock is None:
        _log("another run is still working; this one does nothing")
        return 0
    try:
        return _run()
    finally:
        lock.close()


def _run() -> int:
    step = "check"
    try:
        due, why = check()
        if not due:
            if to_do():
                _log(f"waiting: {why}")
            return 0
        _log(why)
        for n in due:                              # an error ends the loop: 006 never runs without 005
            step = f"study {n}"
            res = STUDIES[n].analyze()
            _log(f"DONE study {n} ({res['label']}): results in reports/study_{n}/results.json")
            _announce(n, res)
    except (Exception, SystemExit) as e:           # e.g. no internet: the next hourly run tries again
        _log(f"FAILED at {step} ({type(e).__name__}: {str(e)[:300]}); the next hourly run tries again")
        _emit("STRATEGY_LAB", "study_timer_failed", f"Studies 005/006 could not be analysed yet ({step}: {type(e).__name__}). "
              "It tries again every hour; details in state/studies/study_timer.log.", "SYSTEM")
        return 1
    return 0


# -- Windows scheduled task -----------------------------------------------------------------------
def task_xml() -> str:
    exe = Path(sys.executable).with_name("pythonw.exe")
    exe = exe if exe.exists() else Path(sys.executable)
    user = _user()
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Runs the CIT study 005 (measured trading costs) and then 006 (order-book imbalance) analyses, once each, after their data window closes. Public data only, no orders. See backend/cit/study_timer.py.</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>{START_LOCAL}</StartBoundary><EndBoundary>{END_LOCAL}</EndBoundary>
      <Repetition><Interval>PT1H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition></TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <DeleteExpiredTaskAfter>P1D</DeleteExpiredTaskAfter>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>"{exe}"</Command><Arguments>-m cit.study_timer run</Arguments><WorkingDirectory>{ROOT / 'backend'}</WorkingDirectory></Exec>
  </Actions>
</Task>"""


def install() -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    xml = STATE / "study_timer_task.xml"
    xml.write_text(task_xml(), encoding="utf-16")
    r = subprocess.run(["schtasks", "/Create", "/TN", TASK, "/XML", str(xml), "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)
    if r.returncode:
        raise SystemExit(r.returncode)


def uninstall() -> None:
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print(r.stdout or r.stderr)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.study_timer")
    ap.add_argument("cmd", choices=["run", "status", "install", "uninstall"])
    a = ap.parse_args(argv)
    if a.cmd == "run":
        raise SystemExit(run())
    if a.cmd == "status":
        due, why = check()
        print(("DUE: " if due else "no action: ") + why)
    elif a.cmd == "install":
        install()
    else:
        uninstall()


if __name__ == "__main__":
    main()
