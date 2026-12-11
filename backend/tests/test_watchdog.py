"""Paper-loop watchdog: restarts only a crashed/rebooted loop, never a deliberate stop or a second copy."""
import xml.etree.ElementTree as ET

from cit import watchdog as wd

NOW = 1_797_000_000_000
OLD = NOW - 10 * 60_000
FRESH = NOW - 30_000


def test_restarts_only_a_dead_running_loop():
    assert wd.decide({"state": "running", "updated_ms": OLD}, NOW, [])[0]
    assert not wd.decide(None, NOW, [])[0]                                          # never started
    assert not wd.decide({"state": "stopped", "updated_ms": OLD}, NOW, [])[0]       # deliberate stop
    assert not wd.decide({"state": "running", "updated_ms": OLD}, NOW, [4772])[0]   # alive (e.g. just woke up)
    assert not wd.decide({"state": "running", "updated_ms": FRESH}, NOW, [])[0]     # starting / just exited


def test_unknown_process_list_never_starts_a_second_copy(monkeypatch):
    import builtins
    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda n, *a, **k: (_ for _ in ()).throw(ImportError()) if n == "psutil" else real(n, *a, **k))
    procs = wd.loop_processes()
    assert procs and not wd.decide({"state": "running", "updated_ms": OLD}, NOW, procs)[0]


def test_process_match_is_exact(monkeypatch):
    class P:
        def __init__(self, pid, cmd): self.info = {"pid": pid, "cmdline": cmd}
    procs = [P(1, ["pythonw.exe", "-m", "cit.live", "--log", "x"]), P(2, ["python.exe", "-c", "print('-m cit.live')"]),
             P(3, ["python.exe", "-m", "cit.live_tools"]), P(4, None)]
    import psutil
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    assert wd.loop_processes() == [1]


def test_check_status_mode_never_acts(tmp_path, monkeypatch):
    (tmp_path / "runner.json").write_text('{"state": "running", "updated_ms": 0}')
    monkeypatch.setattr(wd, "PAPER", tmp_path)
    monkeypatch.setattr(wd, "loop_processes", lambda: [])
    started = []
    monkeypatch.setattr(wd, "start_loop", lambda: started.append(1))
    assert wd.check(act=False)[0] and not started
    assert wd.check(act=True)[0] and started == [1]
    assert "RESTARTED" in (tmp_path / "watchdog.log").read_text()


def test_task_xml_is_valid_and_runs_the_check():
    root = ET.fromstring(wd.task_xml().split("?>", 1)[1])
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert root.find(".//t:Exec/t:Arguments", ns).text == "-m cit.watchdog check"
    assert root.find(".//t:LogonTrigger", ns) is not None and root.find(".//t:EventTrigger", ns) is not None
    assert root.find(".//t:Repetition/t:Interval", ns).text == "PT10M"
    assert root.find(".//t:MultipleInstancesPolicy", ns).text == "IgnoreNew"
