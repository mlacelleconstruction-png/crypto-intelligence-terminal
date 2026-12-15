"""Automatic snapshot sync: refuses to publish on any failed check; the push itself is tested against a
local bare repository (nothing reaches GitHub)."""
import io
import json
import subprocess

import pytest

from cit import pages_sync as ps


@pytest.fixture
def pages(tmp_path, monkeypatch):
    d = tmp_path / "pages"
    monkeypatch.setattr(ps, "PAGES", d)
    monkeypatch.setattr(ps, "SITE", d / "site")
    monkeypatch.setattr(ps, "REPO_DIR", d / "repo.git")
    monkeypatch.setattr(ps, "LOG", d / "sync.log")
    monkeypatch.setattr(ps, "LAST", d / "last.json")
    return d


def make_site(site, ok=True):
    for p in ps.CORE:
        f = site / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}" if p.endswith(".json") else "<html></html>", encoding="utf-8")
    (site / "snapshot" / "health.json").write_text(json.dumps({"ok": ok, "snapshot_taken": "2026-12-14 06:00 UTC"}))


def test_classic_tokens_refused_without_network():
    assert "fine-grained" in ps.check_token("ghp_abc")
    assert "fine-grained" in ps.check_token("gho_abc")


def test_verify_site(tmp_path):
    assert "missing" in ps.verify_site(tmp_path)
    make_site(tmp_path, ok=False)
    assert "ok flag" in ps.verify_site(tmp_path)
    make_site(tmp_path)
    assert ps.verify_site(tmp_path) == ""


def test_no_token_publishes_nothing(pages, monkeypatch):
    monkeypatch.setattr(ps, "read_token", lambda: None)
    monkeypatch.setattr(ps, "api_ok", lambda: pytest.fail("must stop before touching the API"))
    assert ps.run() == 1
    assert "no token" in json.loads(ps.LAST.read_text())["message"]


def test_api_down_publishes_nothing(pages, monkeypatch):
    monkeypatch.setattr(ps, "read_token", lambda: "github_pat_x")
    monkeypatch.setattr(ps, "api_ok", lambda: False)
    monkeypatch.setattr(ps, "publish", lambda *a: pytest.fail("must not publish"))
    assert ps.run() == 1
    assert not json.loads(ps.LAST.read_text())["ok"]


def test_failed_build_or_privacy_scan_publishes_nothing(pages, monkeypatch):
    monkeypatch.setattr(ps, "read_token", lambda: "github_pat_x")
    monkeypatch.setattr(ps, "api_ok", lambda: True)
    monkeypatch.setattr(ps.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 2, "", "PRIVATE DATA FOUND"))
    monkeypatch.setattr(ps, "publish", lambda *a: pytest.fail("must not publish"))
    assert ps.run() == 1
    assert "privacy scan" in json.loads(ps.LAST.read_text())["message"]


def test_credential_helper_answers_github_get_only(monkeypatch, capsys):
    monkeypatch.setattr(ps, "read_token", lambda: "github_pat_secret")
    monkeypatch.setattr("sys.stdin", io.StringIO("protocol=https\nhost=github.com\n"))
    ps.credential("get")
    assert capsys.readouterr().out == "username=x-access-token\npassword=github_pat_secret\n"
    monkeypatch.setattr("sys.stdin", io.StringIO("protocol=https\nhost=example.com\n"))
    ps.credential("get")
    ps.credential("store")
    assert capsys.readouterr().out == ""


def test_publish_replaces_branch_with_one_commit(pages, tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    monkeypatch.setattr(ps, "REMOTE", str(remote))
    site = pages / "site"
    for n in (1, 2):
        make_site(site)
        (site / "snapshot" / "n.json").write_text(str(n))
        for old in (site / "_next").rglob("*.js") if (site / "_next").exists() else []:
            old.unlink()
        (site / "_next" / "static" / "chunks").mkdir(parents=True, exist_ok=True)
        (site / "_next" / "static" / "chunks" / f"page-{n}.js").write_text(f"chunk {n}")
        (site / "_next" / "static" / "chunks" / "shared.js").write_text(f"shared {n}")
        commit = ps.publish(site, f"run {n}")
    log = subprocess.run(["git", "--git-dir", str(remote), "log", "--format=%H %ae", "gh-pages"],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    assert len([l for l in log if l]) == 1                      # history replaced, not grown
    assert log[0].split()[0] == commit and log[0].split()[1] == ps.AUTHOR[1]
    files = subprocess.run(["git", "--git-dir", str(remote), "ls-tree", "-r", "--name-only", "gh-pages"],
                           capture_output=True, text=True, check=True).stdout.split()
    assert ".nojekyll" in files and "review/index.html" in files
    shown = subprocess.run(["git", "--git-dir", str(remote), "show", "gh-pages:snapshot/n.json"],
                           capture_output=True, text=True, check=True).stdout
    assert shown == "2"
    # Script files of the previous publish stay, so pages cached by browsers still load;
    # a file present in both keeps the new build's content.
    assert {"_next/static/chunks/page-1.js", "_next/static/chunks/page-2.js"} <= set(files)
    shared = subprocess.run(["git", "--git-dir", str(remote), "show", "gh-pages:_next/static/chunks/shared.js"],
                            capture_output=True, text=True, check=True).stdout
    assert shared == "shared 2"


def test_task_runs_only_on_mains_power():
    x = ps.task_xml()
    assert "<DisallowStartIfOnBatteries>true" in x and "-m cit.pages_sync run" in x
    assert f"PT{ps.INTERVAL_HOURS}H" in x


def test_shrunken_snapshot_publishes_nothing(pages, monkeypatch):
    monkeypatch.setattr(ps, "read_token", lambda: "github_pat_x")
    monkeypatch.setattr(ps, "api_ok", lambda: True)
    monkeypatch.setattr(ps.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    make_site(pages / "site")                      # 7 data files
    (pages / "published.json").write_text(json.dumps({"files": 93}))
    monkeypatch.setattr(ps, "publish", lambda *a: pytest.fail("must not publish"))
    assert ps.run() == 1
    assert "93 last published" in json.loads(ps.LAST.read_text())["message"]
