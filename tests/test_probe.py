import ast
import io
import json
import sys
from pathlib import Path

import pytest

from observatory import probe
from observatory import state as st

PAYLOADS = Path(__file__).parent / "payloads"


def load(name):
    return json.loads((PAYLOADS / f"{name}.json").read_text())


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k in probe.ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


@pytest.fixture
def home(env, tmp_path):
    h = tmp_path / ".obs"
    env.setenv("OBS_AGENT", "api")
    env.setenv("OBS_HOME", str(h))
    return h


def run(monkeypatch, capsys, argv, stdin=""):
    if not isinstance(stdin, str):
        stdin = json.dumps(stdin)
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = probe.main(argv)
    return code, capsys.readouterr().out


def hook(env, capsys, event, payload):
    return run(env, capsys, ["hook", event], payload)


def state(home):
    return st.read_state(str(home), "api")


def debug_lines(home):
    path = home / probe.DEBUG_FILE
    return [json.loads(line) for line in path.read_text().splitlines()]


def statusline_payload(pct, tokens=None, sid="s1"):
    cw = {"used_percentage": pct}
    if tokens is not None:
        cw["total_input_tokens"] = tokens
    return {"session_id": sid, "context_window": cw}


# Finding the agent, debug mode, errors


def test_silent_without_agent(env, capsys, tmp_path):
    code, out = run(env, capsys, ["statusline"], statusline_payload(10))
    assert code == 0
    assert out == ""
    assert not (tmp_path / ".obs").exists()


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
    assert st.read_state(str(home), "ui")["ctx_pct"] == 5


def test_debug_appends_every_payload(env, capsys, home):
    env.setenv("OBS_PROBE_DEBUG", "1")
    hook(env, capsys, "prompt", {"prompt": "hi"})
    hook(env, capsys, "stop", "not json")
    first, second = debug_lines(home)
    assert first["cmd"] == "hook" and first["event"] == "prompt"
    assert first["payload"] == {"prompt": "hi"}
    assert first["env"]["OBS_AGENT"] == "api"
    assert second["event"] == "stop"
    assert second["raw"] == "not json"


def test_no_debug_file_without_flag(env, capsys, home):
    hook(env, capsys, "stop", {})
    assert not (home / probe.DEBUG_FILE).exists()


def test_hook_prints_nothing(env, capsys, home):
    _, out = hook(env, capsys, "session-start", {"source": "clear"})
    assert out == ""


def test_errors_exit_zero_and_are_logged(env, capsys, home):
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


def test_corrupt_state_file_is_replaced(env, capsys, home):
    (home / "agents").mkdir(parents=True)
    (home / "agents" / "api.json").write_text("{half writ")
    code, _ = hook(env, capsys, "stop", {})
    assert code == 0
    assert state(home)["state"] == "idle"


# Status line


def test_statusline_m0_sample(env, capsys, home):
    _, out = run(env, capsys, ["statusline"], load("m0_statusline"))
    assert out == "api · ctx 39k 10%\n"
    s = state(home)
    assert (s["ctx_pct"], s["ctx_tokens"], s["ctx_size"]) == (10, 39406, 1000000)
    assert s["tokens_base"] == 39406
    assert s["session_id"] == "ae31b7c9"
    assert s["ctx_at"]
    assert s["hook_at"] is None  # the status line is not a hook


def test_null_percentage_is_unknown(env, capsys, home):
    _, out = run(env, capsys, ["statusline"], load("m0_statusline_null"))
    assert out == "api · ctx ?\n"
    s = state(home)
    assert s["ctx_pct"] is None and s["ctx_tokens"] is None
    assert s["tokens_base"] is None
    assert s["ctx_size"] == 1000000


def test_fractional_percentage_rounds(env, capsys, home):
    _, out = run(env, capsys, ["statusline"], statusline_payload(52.6))
    assert out == "api · ctx 53%\n"


def test_tokens_base_is_first_known_reading(env, capsys, home):
    run(env, capsys, ["statusline"], load("m0_statusline_null"))
    run(env, capsys, ["statusline"], statusline_payload(10, 40000))
    run(env, capsys, ["statusline"], statusline_payload(12, 52000))
    s = state(home)
    assert s["tokens_base"] == 40000
    assert s["ctx_tokens"] == 52000


def test_statusline_shows_limits(env, capsys, home):
    home.mkdir()
    (home / "limits.json").write_text(json.dumps({"soft": 150000, "hard": 220000}))
    _, out = run(env, capsys, ["statusline"], statusline_payload(9, 84210))
    assert out == "api · ctx 84k 9% · 150k/220k\n"


def test_bad_limits_file_is_left_out(env, capsys, home):
    home.mkdir()
    (home / "limits.json").write_text("{nope")
    _, out = run(env, capsys, ["statusline"], statusline_payload(9, 84210))
    assert out == "api · ctx 84k 9%\n"


def test_statusline_while_relaying(env, capsys, home):
    st.update_state(str(home), "api", lambda s: s["relay"].update(phase="handoff"))
    _, out = run(env, capsys, ["statusline"], statusline_payload(15, 153000))
    assert out == "api · relaying\n"
    assert state(home)["ctx_tokens"] == 153000


def test_late_statusline_from_cleared_session_is_ignored(env, capsys, home):
    hook(env, capsys, "session-start", {"session_id": "old", "source": "startup"})
    run(env, capsys, ["statusline"], statusline_payload(30, 300000, sid="old"))
    hook(env, capsys, "session-start", {"session_id": "new", "source": "clear"})
    _, out = run(env, capsys, ["statusline"], statusline_payload(30, 300000, sid="old"))
    s = state(home)
    assert s["ctx_tokens"] is None and s["tokens_base"] is None
    assert out == "api · ctx ?\n"
    run(env, capsys, ["statusline"], statusline_payload(10, 41000, sid="new"))
    s = state(home)
    assert s["ctx_tokens"] == 41000 and s["tokens_base"] == 41000


# Hooks: busy, idle, waiting


def test_m0_session_prompt_stop(env, capsys, home):
    hook(env, capsys, "session-start", load("m0_session_start"))
    s = state(home)
    assert s["state"] == "idle" and s["session_id"] == "d8e17052"
    hook(env, capsys, "prompt", load("m0_prompt"))
    s = state(home)
    assert s["state"] == "busy"
    assert s["last_prompt_tag"] is None and s["last_prompt_at"]
    assert s["hook_at"] == s["last_prompt_at"]
    hook(env, capsys, "stop", load("m0_stop"))
    assert state(home)["state"] == "idle"


def test_state_at_changes_only_with_state(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "a"})
    first = state(home)["state_at"]
    hook(env, capsys, "post-tool", {"tool_name": "Grep", "tool_input": {}})
    s = state(home)
    assert s["state_at"] == first
    assert s["hook_at"] >= first


@pytest.mark.parametrize("kind", ["permission_prompt", "elicitation_dialog"])
def test_notification_sets_waiting(env, capsys, home, kind):
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "notification", {"notification_type": kind})
    assert state(home)["state"] == "waiting"
    hook(env, capsys, "notification", {"notification_type": kind})  # still the same wait
    (ev,) = st.read_events(str(home))
    assert ev["event"] == "waiting" and ev["kind"] == kind


def test_idle_prompt_turns_busy_into_idle(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "notification", {"notification_type": "idle_prompt"})
    assert state(home)["state"] == "idle"


def test_idle_prompt_never_sets_waiting_or_leaves_waiting(env, capsys, home):
    hook(env, capsys, "stop", {})
    hook(env, capsys, "notification", {"notification_type": "idle_prompt"})
    assert state(home)["state"] == "idle"
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "notification", {"notification_type": "permission_prompt"})
    hook(env, capsys, "notification", {"notification_type": "idle_prompt"})
    assert state(home)["state"] == "waiting"


def test_other_notifications_ignored(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "notification", {"notification_type": "auth_success"})
    assert state(home)["state"] == "busy"


def test_post_tool_leaves_waiting(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "notification", {"notification_type": "permission_prompt"})
    hook(env, capsys, "post-tool", {"tool_name": "Bash", "tool_input": {"command": "ls"}})
    assert state(home)["state"] == "busy"


def test_post_tool_does_not_wake_idle(env, capsys, home):
    hook(env, capsys, "stop", {})
    hook(env, capsys, "post-tool", {"tool_name": "Read", "tool_input": {"file_path": "/x"}})
    assert state(home)["state"] == "idle"


# Relay tag


@pytest.mark.parametrize(
    "prompt, tag",
    [
        ("[obs-relay 3f9a] Context is filling up, so you will be restarted.", "3f9a"),
        ("no tag here", None),
        ("[obs-relay] missing id", None),
        ("obs-relay 3f9a without brackets", None),
        (
            '\n\n<pasted_content id="1491">\n[obs-relay b07c] long text\n'
            '</pasted_content id="1491">\n\nrest',
            "b07c",
        ),
        ("user text, then [obs-relay 00ff] in the middle", "00ff"),
    ],
)
def test_relay_tag(prompt, tag):
    assert probe.relay_tag(prompt) == tag


def test_prompt_records_tag_then_clears_it(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "[obs-relay 3f9a] Continue."})
    assert state(home)["last_prompt_tag"] == "3f9a"
    hook(env, capsys, "prompt", {"prompt": "what are you doing?"})
    assert state(home)["last_prompt_tag"] is None


def test_task_notification_is_not_a_user_prompt(env, capsys, home):
    """Seen in big run C-2: a backgrounded command's notice paused the agent."""
    hook(env, capsys, "prompt", {"prompt": "[obs-relay start] Read your brief."})
    before = state(home)["last_prompt_at"]
    hook(env, capsys, "stop", {})
    notice = "<task-notification>\n<task-id>bg0nknwbi</task-id>\n<status>failed</status>"
    hook(env, capsys, "prompt", {"prompt": notice})
    s = state(home)
    assert s["state"] == "busy"  # a new turn all the same
    assert s["last_prompt_tag"] == "start" and s["last_prompt_at"] == before


# PostToolUse counts


def test_read_counts_relative_to_worktree(env, capsys, home, tmp_path):
    wt = tmp_path / "repo-obs-api"
    (wt / ".work").mkdir(parents=True)
    (wt / "src").mkdir()
    for _ in range(3):
        hook(
            env,
            capsys,
            "post-tool",
            {
                "cwd": str(wt / "src"),
                "tool_name": "Read",
                "tool_input": {"file_path": str(wt / "src" / "routes.py")},
            },
        )
    hook(
        env,
        capsys,
        "post-tool",
        {"cwd": str(wt), "tool_name": "Read", "tool_input": {"file_path": "/etc/hosts"}},
    )
    assert state(home)["reads"] == {"src/routes.py": 3, "/etc/hosts": 1}


@pytest.mark.parametrize(
    "payload, failed",
    [
        ({"tool_response": {"stdout": "", "stderr": "", "interrupted": False}}, False),
        ({"tool_response": {"is_error": True}}, True),
        ({"tool_response": {"exit_code": 2}}, True),
        ({"tool_response": {"exit_code": 0}}, False),
        ({"tool_response": "Exit code 1"}, False),
        ({"hook_event_name": "PostToolUseFailure", "error": "Exit code 1"}, True),
    ],
)
def test_bash_failed(payload, failed):
    assert probe.bash_failed(payload) is failed


def test_failed_commands_counted_by_text(env, capsys, home):
    fail = {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash"}
    for cmd in ["uv run pytest -q", "  uv run pytest -q\n", "ls"]:
        hook(env, capsys, "post-tool", {**fail, "tool_input": {"command": cmd}})
    ok = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": {}}
    hook(env, capsys, "post-tool", ok)
    long = "x" * 500
    hook(env, capsys, "post-tool", {**fail, "tool_input": {"command": long}})
    assert state(home)["fails"] == {"uv run pytest -q": 2, "ls": 1, "x" * 200: 1}


# /clear


def test_clear_resets_context_and_counts_and_logs(env, capsys, home):
    hook(env, capsys, "session-start", {"session_id": "a", "source": "startup"})
    run(env, capsys, ["statusline"], statusline_payload(20, 200000, sid="a"))
    hook(
        env,
        capsys,
        "post-tool",
        {"tool_name": "Read", "tool_input": {"file_path": "/f"}},
    )
    hook(env, capsys, "session-start", {"session_id": "b", "source": "clear"})
    s = state(home)
    assert s["cleared_at"] and s["cleared_at"] == s["hook_at"]
    assert (s["ctx_pct"], s["ctx_tokens"], s["tokens_base"]) == (None, None, None)
    assert s["reads"] == {} and s["fails"] == {}
    assert s["session_id"] == "b" and s["prev_session_id"] == "a"
    assert s["ctx_size"] is None or s["ctx_size"] > 0
    (ev,) = st.read_events(str(home))
    assert ev["event"] == "cleared" and ev["agent"] == "api" and ev["ts"]


def test_compact_does_not_reset(env, capsys, home):
    run(env, capsys, ["statusline"], statusline_payload(20, 200000))
    hook(env, capsys, "prompt", {"prompt": "go"})
    hook(env, capsys, "session-start", {"session_id": "s1", "source": "compact"})
    s = state(home)
    assert s["tokens_base"] == 200000 and s["cleared_at"] is None
    assert s["state"] == "busy"
    assert st.read_events(str(home)) == []


# Imports


def _imports(module):
    tree = ast.parse(Path(module.__file__).read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{a.name}" for a in node.names}
    return names


@pytest.mark.parametrize("module", [probe, st])
def test_stdlib_only(module):
    allowed = set(sys.stdlib_module_names) | {"observatory", "observatory.state"}
    tops = {n.split(".")[0] for n in _imports(module)}
    assert {n for n in _imports(module) if n.split(".")[0] not in sys.stdlib_module_names} <= (
        allowed
    )
    assert not tops & {"typer", "rich", "yaml"}


# Payloads captured in the M1 hand-started session (Claude Code 2.1.339)


def test_m1_tagged_prompt(env, capsys, home):
    hook(env, capsys, "prompt", load("m1_prompt_tagged"))
    s = state(home)
    assert s["state"] == "busy" and s["last_prompt_tag"] == "3f9a"


def test_m1_permission_then_failed_bash(env, capsys, home):
    hook(env, capsys, "prompt", {"prompt": "run it"})
    hook(env, capsys, "notification", load("m1_notification_permission"))
    assert state(home)["state"] == "waiting"
    hook(env, capsys, "post-tool", load("m1_post_tool_failure_bash"))
    s = state(home)
    assert s["state"] == "busy"
    assert s["fails"] == {"mkdir /obs-m1-should-fail": 1}


def test_m1_read(env, capsys, home):
    hook(env, capsys, "post-tool", load("m1_post_tool_read"))
    assert state(home)["reads"] == {"/w/observatory-obs-m1test/SPEC.md": 1}
