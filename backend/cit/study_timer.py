"""Runs study 005's analysis by itself once its data window has closed.

    python -m cit.study_timer run        # what the scheduled task runs: analyse if due, otherwise do nothing
    python -m cit.study_timer status     # decide only, print the reason, change nothing
    python -m cit.study_timer install    # register the Windows scheduled task
    python -m cit.study_timer uninstall  # remove it

The task starts on 2026-12-25 at 00:30 local time and repeats every hour until 2027-01-10, then Windows
deletes it. The repeats matter only if the PC was off, the exchange could not be reached, or the window
closes late (the protocol allows up to 2027-01-08); once the results exist every run does nothing.

It adds no rule of its own: `study005.analyze` still refuses an open window and a second run, and
nothing here computes or logs a cost statistic. A failed attempt leaves no results behind (they are
written last), so trying again an hour later is still the study's one run. Study 006 is not started.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from . import study005
from .config import ROOT
from .watchdog import _user

STATE = ROOT / "state" / "studies"
TASK = "CIT study 005 analysis"
START_LOCAL = "2026-12-25T00:30:00"
END_LOCAL = "2027-01-10T00:00:00"                # after the forced close at 2027-01-08 00:00 UTC


def _log(msg: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "study_005_timer.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")


def decide(done: bool, window: dict | None) -> tuple[bool, str]:
    """Pure decision: (analyse now?, reason)."""
    if done:
        return False, "study 005 already has its results; it is run once only"
    if not window or not window.get("complete"):
        w = window or {}
        fewest = min(w.get("snapshots_per_asset", {}).values(), default=0)
        return False, (f"window still open ({w.get('days_elapsed', 0)} of >= {study005.MIN_DAYS} days, "
                       f"fewest snapshots {fewest} of {study005.MIN_SNAPSHOTS})")
    return True, "window closed and no results yet"


def check() -> tuple[bool, str]:
    done = (study005.OUT / "results.json").exists()
    return decide(done, None if done else study005.status()["window"])


def run() -> int:
    try:
        due, why = check()
        if not due:
            if not (study005.OUT / "results.json").exists():
                _log(f"waiting: {why}")
            return 0
        _log(f"starting the analysis: {why}")
        res = study005.analyze()
    except (Exception, SystemExit) as e:          # e.g. no internet: the next hourly run tries again
        _log(f"FAILED ({type(e).__name__}: {str(e)[:300]}); no results were saved, the next hourly run tries again")
        return 1
    _log(f"DONE ({res['label']}): results in reports/study_005/results.json")
    try:
        from . import events
        events.emit("LIQUIDITY", "study_005_done", f"Study 005 (measured trading costs) has been analysed: {res['label']}. "
                    "Verdicts are on the paper-trading page.", data_kind="LIVE_PUBLIC_DATA")
    except Exception:
        pass
    return 0


# -- Windows scheduled task -----------------------------------------------------------------------
def task_xml() -> str:
    exe = Path(sys.executable).with_name("pythonw.exe")
    exe = exe if exe.exists() else Path(sys.executable)
    user = _user()
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Runs the CIT study 005 analysis (measured trading costs) once, after its data window closes. Public data only, no orders. See backend/cit/study_timer.py.</Description></RegistrationInfo>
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
    xml = STATE / "study_005_task.xml"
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
