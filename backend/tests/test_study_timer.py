"""Study 005's timer: analyses only a closed window, once, and never logs a cost figure."""
import xml.etree.ElementTree as ET

import pytest

from cit import study005 as s5
from cit import study_timer as st

OPEN = {"complete": False, "days_elapsed": 8.9, "snapshots_per_asset": {"BTC": 12680, "ETH": 12681}}
CLOSED = {"complete": True, "underpowered": False}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """Temp folders, and counters instead of the real window and analysis."""
    calls = []
    monkeypatch.setattr(st, "STATE", tmp_path / "studies")
    monkeypatch.setattr(s5, "OUT", tmp_path / "study_005")

    def setup(window, result=None, error=None):
        monkeypatch.setattr(s5, "status", lambda: {"window": window})

        def analyze():
            calls.append(1)
            if error is not None:
                raise error
            s5.OUT.mkdir(parents=True, exist_ok=True)
            (s5.OUT / "results.json").write_text("{}")
            return result or {"label": "CONFIRMATORY", "primary": [{"asset": "BTC", "median_bps": 123.456}]}
        monkeypatch.setattr(s5, "analyze", analyze)
        return calls, lambda: (st.STATE / "study_005_timer.log").read_text(encoding="utf-8")
    return setup


def test_decision():
    assert st.decide(False, CLOSED)[0]
    assert not st.decide(True, None)[0]
    assert not st.decide(True, CLOSED)[0]
    assert not st.decide(False, None)[0]
    assert not st.decide(False, {"start_ts": None, "complete": False})[0]      # nothing recorded yet
    due, why = st.decide(False, OPEN)
    assert not due and "8.9 of >= 14 days" in why and "12680" in why


def test_open_window_is_left_alone(box):
    calls, log = box(OPEN)
    assert st.run() == 0 and not calls
    assert "waiting" in log() and not (s5.OUT / "results.json").exists()


def test_closed_window_is_analysed_once(box):
    calls, log = box(CLOSED)
    assert st.run() == 0 and calls == [1]
    first = log()
    assert "DONE (CONFIRMATORY)" in first and "123.456" not in first           # no figure in the log
    assert st.run() == 0 and calls == [1] and log() == first                   # hourly repeats stay silent


@pytest.mark.parametrize("error", [RuntimeError("no internet"), SystemExit("window not complete")])
def test_a_failed_attempt_is_logged_and_tried_again(box, error):
    calls, log = box(CLOSED, error=error)
    assert st.run() == 1 and "FAILED" in log()
    assert st.check()[0]                                                       # still due
    calls, log = box(CLOSED)
    assert st.run() == 0 and "DONE" in log()


def test_unreadable_recording_does_not_crash_the_task(box, monkeypatch):
    _, log = box(CLOSED)
    monkeypatch.setattr(s5, "status", lambda: (_ for _ in ()).throw(ValueError("half-written line")))
    assert st.run() == 1 and "half-written line" in log()


def test_status_changes_nothing(box, capsys):
    calls, _ = box(CLOSED)
    st.main(["status"])
    assert "DUE" in capsys.readouterr().out and not calls and not st.STATE.exists()


def test_real_gates_stay_in_force(tmp_path, monkeypatch):
    """Even if the timer fired early, study 005 itself refuses an open window."""
    import pandas as pd
    monkeypatch.setattr(s5, "OUT", tmp_path)
    monkeypatch.setattr(st, "STATE", tmp_path / "studies")
    start = 1_796_921_046_581
    monkeypatch.setattr(s5, "load_v2", lambda cfg: pd.DataFrame({"asset": ["BTC"], "ts": [start]}))
    monkeypatch.setattr(s5.time, "time", lambda: (start + 9 * s5.DAY_MS) / 1000)
    monkeypatch.setattr(st, "check", lambda: (True, "forced"))
    assert st.run() == 1 and not (tmp_path / "results.json").exists()
    assert "window not complete" in (tmp_path / "studies" / "study_005_timer.log").read_text(encoding="utf-8")


def test_task_xml():
    root = ET.fromstring(st.task_xml().split("?>", 1)[1])
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    get = lambda p: root.find(f".//t:{p}", ns).text
    assert get("Exec/t:Arguments") == "-m cit.study_timer run"
    assert get("StartBoundary") == "2026-12-25T00:30:00" and get("EndBoundary") == "2027-01-10T00:00:00"
    assert get("Repetition/t:Interval") == "PT1H" and get("MultipleInstancesPolicy") == "IgnoreNew"
    assert get("StartWhenAvailable") == "true" and get("DisallowStartIfOnBatteries") == "false"
