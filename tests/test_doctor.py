import json
import subprocess
import sys

from rich.console import Console
from typer.testing import CliRunner

from observatory import doctor
from observatory.cli import app


def fake_proc(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


def test_check_tool_missing(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    c = doctor.check_tool("tmux", ["-V"])
    assert not c.ok and "not found" in c.detail


def test_check_tool_version(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(doctor, "_run", lambda cmd, **kw: fake_proc("tmux 3.8\n"))
    c = doctor.check_tool("tmux", ["-V"])
    assert c.ok and c.detail == "tmux 3.8"


def test_check_tool_nonzero_exit(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(doctor, "_run", lambda cmd, **kw: fake_proc("", 1, "boom"))
    assert not doctor.check_tool("git", ["--version"]).ok


def test_probe_smoke_runs_real_probe(monkeypatch):
    # Use the in-repo module, not whatever obs-probe is installed.
    cmd = [sys.executable, "-m", "observatory.probe"]
    monkeypatch.setattr(doctor, "probe_command", lambda: cmd)
    c = doctor.check_probe_smoke()
    assert c.ok, c.detail


def test_claude_print_reports_keys(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/claude")
    payload = {"type": "result", "result": "ok", "session_id": "x", "permission_denials": []}
    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **kw: fake_proc(json.dumps(payload)))
    c = doctor.check_claude_print()
    assert c.ok and not c.warn
    assert "result" in c.detail and "session_id" in c.detail


def test_claude_print_warns_on_denials(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/claude")
    payload = {"result": "ok", "permission_denials": [{"tool_name": "Glob"}]}
    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **kw: fake_proc(json.dumps(payload)))
    c = doctor.check_claude_print()
    assert c.ok and c.warn


def test_claude_print_rejects_non_json(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **kw: fake_proc("hello"))
    assert not doctor.check_claude_print().ok


def test_run_fails_when_a_check_fails(monkeypatch):
    checks = [doctor.Check("git", True, "v"), doctor.Check("tmux", False, "x")]
    monkeypatch.setattr(doctor, "collect", lambda live: checks)
    assert doctor.run(console=Console(file=open("/dev/null", "w"))) is False


def test_cli_doctor_exit_code(monkeypatch):
    monkeypatch.setattr(doctor, "collect", lambda live: [doctor.Check("git", True, "v")])
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "git" in result.output
