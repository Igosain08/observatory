import io
import json

import pytest

from observatory import probe


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k in probe.ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


def run(monkeypatch, capsys, argv, stdin=""):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = probe.main(argv)
    return code, capsys.readouterr().out


def debug_lines(home):
    path = home / probe.DEBUG_FILE
    return [json.loads(line) for line in path.read_text().splitlines()]


def statusline_payload(pct):
    return json.dumps({"session_id": "s1", "context_window": {"used_percentage": pct}})


def test_silent_without_agent(env, capsys, tmp_path):
    code, out = run(env, capsys, ["statusline"], statusline_payload(10))
    assert code == 0
    assert out == ""
    assert not (tmp_path / ".obs").exists()


def test_statusline_from_env(env, capsys, tmp_path):
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(tmp_path / ".obs"))
    code, out = run(env, capsys, ["statusline"], statusline_payload(52.6))
    assert code == 0
    assert out == "api · ctx 53%\n"


def test_null_percentage_is_unknown(env, capsys, tmp_path):
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(tmp_path / ".obs"))
    _, out = run(env, capsys, ["statusline"], statusline_payload(None))
    assert out == "api · ctx ?\n"


def test_finds_agent_via_obs_json(env, capsys, tmp_path):
    home = tmp_path / "repo" / ".obs"
    wt = tmp_path / "repo-obs-ui"
    (wt / ".work").mkdir(parents=True)
    (wt / ".work" / "obs.json").write_text(json.dumps({"agent": "ui", "home": str(home)}))
    sub = wt / "src" / "deep"
    sub.mkdir(parents=True)
    env.chdir(sub)
    env.setenv("OBS_PROBE_DEBUG", "1")
    _, out = run(env, capsys, ["statusline"], statusline_payload(5))
    assert out == "ui · ctx 5%\n"
    (rec,) = debug_lines(home)
    assert rec["found_via"] == "obs.json"
    assert rec["env"]["OBS_AGENT"] is None


def test_debug_appends_every_payload(env, capsys, tmp_path):
    home = tmp_path / ".obs"
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(home))
    env.setenv("OBS_PROBE_DEBUG", "1")
    run(env, capsys, ["hook", "prompt"], json.dumps({"prompt": "hi"}))
    run(env, capsys, ["hook", "stop"], "not json")
    first, second = debug_lines(home)
    assert first["cmd"] == "hook" and first["event"] == "prompt"
    assert first["payload"] == {"prompt": "hi"}
    assert first["env"]["OBS_AGENT"] == "api"
    assert second["event"] == "stop"
    assert second["raw"] == "not json"


def test_no_debug_file_without_flag(env, capsys, tmp_path):
    home = tmp_path / ".obs"
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(home))
    run(env, capsys, ["hook", "stop"], "{}")
    assert not (home / probe.DEBUG_FILE).exists()


def test_hook_prints_nothing(env, capsys, tmp_path):
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(tmp_path / ".obs"))
    _, out = run(env, capsys, ["hook", "session-start"], json.dumps({"source": "clear"}))
    assert out == ""


def test_errors_exit_zero_and_are_logged(env, capsys, tmp_path):
    home = tmp_path / ".obs"
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(home))
    env.setattr(probe, "format_statusline", lambda *a: 1 / 0)
    code, out = run(env, capsys, ["statusline"], "{}")
    assert code == 0
    assert out == ""
    assert "ZeroDivisionError" in (home / probe.ERROR_FILE).read_text()


def test_bad_obs_json_exits_zero(env, capsys, tmp_path):
    (tmp_path / ".work").mkdir()
    (tmp_path / ".work" / "obs.json").write_text("{broken")
    code, out = run(env, capsys, ["statusline"], "{}")
    assert code == 0
    assert out == ""


def test_probe_imports_stdlib_only():
    import ast
    import sys
    from pathlib import Path

    tree = ast.parse(Path(probe.__file__).read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert names <= set(sys.stdlib_module_names)
