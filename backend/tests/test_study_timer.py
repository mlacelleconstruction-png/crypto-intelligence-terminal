"""The timer for studies 005 and 006: only a closed window, 005 before 006, once each, no figure in its log."""
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from cit import events
from cit import study005 as s5
from cit import study006 as s6
from cit import study_timer as st

OPEN = {"complete": False, "days_elapsed": 8.9, "snapshots_per_asset": {"BTC": 12680, "ETH": 12681}}
CLOSED = {"complete": True, "underpowered": False}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """Temp folders, and stand-ins for the real window and analyses that record the order of calls."""
    calls = []
    monkeypatch.setattr(st, "STATE", tmp_path / "studies")
    monkeypatch.setattr(s5, "OUT", tmp_path / "study_005")
    monkeypatch.setattr(s6, "OUT", tmp_path / "study_006")

    def setup(window, errors=None):
        monkeypatch.setattr(s5, "status", lambda: {"window": window})

        def fake(n, mod):
            def analyze():
                calls.append(n)
                if errors and n in errors:
                    raise errors[n]
                mod.OUT.mkdir(parents=True, exist_ok=True)
                (mod.OUT / "results.json").write_text("{}")
                return {"label": "CONFIRMATORY", "all_pass": False, "median_bps": 123.456}
            return analyze
        monkeypatch.setattr(s5, "analyze", fake("005", s5))
        monkeypatch.setattr(s6, "analyze", fake("006", s6))
        return calls, lambda: (st.STATE / "study_timer.log").read_text(encoding="utf-8")
    return setup


def test_decision():
    assert st.decide(["005", "006"], CLOSED)[0] == ["005", "006"]
    assert st.decide(["006"], CLOSED)[0] == ["006"]
    assert st.decide([], None)[0] == [] and st.decide([], CLOSED)[0] == []
    assert st.decide(["005", "006"], None)[0] == []
    assert st.decide(["005", "006"], {"start_ts": None, "complete": False})[0] == []      # nothing recorded yet
    due, why = st.decide(["005", "006"], OPEN)
    assert due == [] and "8.9 of >= 14 days" in why and "12680" in why


def test_open_window_is_left_alone(box):
    calls, log = box(OPEN)
    assert st.run() == 0 and not calls
    assert "waiting" in log() and st.to_do() == ["005", "006"]


def test_closed_window_runs_005_then_006_once(box):
    calls, log = box(CLOSED)
    assert st.run() == 0 and calls == ["005", "006"]
    first = log()
    assert "DONE study 005 (CONFIRMATORY)" in first and "DONE study 006 (CONFIRMATORY)" in first
    assert "123.456" not in first                                              # no figure in the log
    assert [e["kind"] for e in events.recent()] == ["study_005_done", "study_006_done"]
    assert "passed: no" in events.recent()[-1]["message"]
    assert st.run() == 0 and calls == ["005", "006"] and log() == first        # hourly repeats stay silent


@pytest.mark.parametrize("error", [RuntimeError("no internet"), SystemExit("window not complete")])
def test_006_is_not_tried_when_005_fails(box, error):
    calls, log = box(CLOSED, errors={"005": error})
    assert st.run() == 1 and calls == ["005"] and "FAILED at study 005" in log()
    assert st.check()[0] == ["005", "006"]                                     # both still due
    box(CLOSED)
    assert st.run() == 0 and calls == ["005", "005", "006"]


def test_only_006_is_retried_when_only_006_fails(box):
    calls, log = box(CLOSED, errors={"006": RuntimeError("out of memory")})
    assert st.run() == 1 and "DONE study 005" in log() and "FAILED at study 006" in log()
    box(CLOSED)
    assert st.run() == 0 and calls == ["005", "006", "006"] and st.to_do() == []


def test_unreadable_recording_does_not_crash_the_task(box, monkeypatch):
    calls, log = box(CLOSED)
    monkeypatch.setattr(s5, "status", lambda: (_ for _ in ()).throw(ValueError("half-written line")))
    assert st.run() == 1 and "FAILED at check" in log() and not calls


def test_a_failure_shows_on_the_dashboard(box):
    box(CLOSED, errors={"005": RuntimeError("no internet")})
    st.run()
    ev = events.recent()[-1]
    assert ev["kind"] == "study_timer_failed" and "study 005: RuntimeError" in ev["message"]
    assert "no internet" not in ev["message"]                                  # details stay in the log


def test_two_runs_cannot_overlap(box):
    calls, log = box(CLOSED)
    held = st._lock()
    assert held is not None
    assert st.run() == 0 and not calls and "another run is still working" in log()
    held.close()
    assert st.run() == 0 and calls == ["005", "006"]


def test_status_changes_nothing(box, capsys):
    calls, _ = box(CLOSED)
    st.main(["status"])
    assert "DUE: window closed; to analyse: 005, then 006" in capsys.readouterr().out
    assert not calls and not st.STATE.exists()


def test_real_gates_stay_in_force(tmp_path, monkeypatch):
    """Even if the timer fired early or out of order, the studies' own checks refuse."""
    monkeypatch.setattr(s5, "OUT", tmp_path / "study_005")
    monkeypatch.setattr(s6, "OUT", tmp_path / "study_006")
    monkeypatch.setattr(st, "STATE", tmp_path / "studies")
    start = 1_796_921_046_581
    monkeypatch.setattr(s5, "load_v2", lambda cfg: pd.DataFrame({"asset": ["BTC"], "ts": [start]}))
    monkeypatch.setattr(s5.time, "time", lambda: (start + 9 * s5.DAY_MS) / 1000)
    for due, reason in ((["005", "006"], "window not complete"), (["006"], "needs study 005's results first")):
        monkeypatch.setattr(st, "check", lambda due=due: (due, "forced"))
        assert st.run() == 1 and st.to_do() == ["005", "006"]
        assert reason in (tmp_path / "studies" / "study_timer.log").read_text(encoding="utf-8")


def test_task_xml():
    root = ET.fromstring(st.task_xml().split("?>", 1)[1])
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    get = lambda p: root.find(f".//t:{p}", ns).text
    assert get("Exec/t:Arguments") == "-m cit.study_timer run"
    assert get("StartBoundary") == "2026-12-25T00:30:00" and get("EndBoundary") == "2027-01-10T00:00:00"
    assert get("Repetition/t:Interval") == "PT1H" and get("MultipleInstancesPolicy") == "IgnoreNew"
    assert get("StartWhenAvailable") == "true" and get("DisallowStartIfOnBatteries") == "false"
