"""obs-probe: the entry point Claude Code calls for the status line and hooks.

Standard library only, and fast: it runs on every status line refresh.
Every handler exits 0, even on error. See SPEC.md section 7.

Usage:
    obs-probe statusline
    obs-probe hook prompt|stop|notification|post-tool|session-start

Set OBS_PROBE_DEBUG=1 to append every raw payload to <OBS_HOME>/probe-debug.jsonl.
"""

from __future__ import annotations

import json
import os
import re
import sys
import traceback

from observatory import state as st

DEBUG_FILE = "probe-debug.jsonl"
ERROR_FILE = "probe-errors.log"
LIMITS_FILE = "limits.json"
ENV_KEYS = ("OBS_AGENT", "OBS_HOME", "OBS_PROBE_DEBUG")

RELAY_TAG = re.compile(r"\[obs-relay ([0-9A-Za-z]+)\]")
# Prompts Claude Code submits by itself, such as the notice that a backgrounded
# command finished. They fire UserPromptSubmit like a typed prompt, but no person
# typed them (docs/platform-notes.md, M9 checks).
SYSTEM_PROMPT = re.compile(r"^\s*<task-notification>")
RELAYING_PHASES = ("handoff", "clear", "resume")
WAITING_TYPES = ("permission_prompt", "elicitation_dialog")
COMMAND_KEY_MAX = 200

_now = st.now
append_line = st.append_line


def find_agent(cwd: str | None = None) -> tuple[str, str, str] | None:
    """Return (agent, home, source), or None when this is not an Observatory session.

    Uses OBS_AGENT and OBS_HOME when both are set, otherwise walks up from the
    working directory looking for .work/obs.json.
    """
    agent = os.environ.get("OBS_AGENT")
    home = os.environ.get("OBS_HOME")
    if agent and home:
        return agent, home, "env"
    d = os.path.abspath(cwd or os.getcwd())
    while True:
        path = os.path.join(d, ".work", "obs.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data["agent"], data["home"], "obs.json"
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def find_worktree(cwd: str | None) -> str | None:
    """The nearest directory at or above `cwd` that holds a .work directory."""
    if not cwd:
        return None
    d = os.path.abspath(cwd)
    while True:
        if os.path.isdir(os.path.join(d, ".work")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _read_stdin() -> str:
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    return sys.stdin.read()


def _parse(raw: str) -> dict | None:
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _set_state(s: dict, value: str, at: str) -> None:
    if s["state"] != value:
        s["state"] = value
        s["state_at"] = at


def read_limits(home: str) -> dict | None:
    try:
        with open(os.path.join(home, LIMITS_FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("soft"), int) and isinstance(
        data.get("hard"), int
    ):
        return data
    return None


def _k(tokens: int) -> str:
    return f"{round(tokens / 1000)}k"


# Status line


def context_from(payload: dict | None) -> tuple[int | None, int | None, int | None]:
    """(pct, tokens, size) from a status line payload. None means unknown.

    A null used_percentage is unknown, not zero, and so is a total_input_tokens
    of 0 alongside it (the shape before the first response and after /clear).
    """
    cw = (payload or {}).get("context_window") or {}
    pct = cw.get("used_percentage")
    tokens = cw.get("total_input_tokens")
    size = cw.get("context_window_size")
    pct = round(pct) if isinstance(pct, (int, float)) else None
    tokens = tokens if isinstance(tokens, int) else None
    if pct is None and not tokens:
        tokens = None
    size = size if isinstance(size, int) else None
    return pct, tokens, size


def apply_statusline(s: dict, payload: dict | None, at: str) -> bool:
    """Record context usage. Returns False for a late payload from a cleared session."""
    sid = (payload or {}).get("session_id")
    if sid and sid == s["prev_session_id"]:
        return False
    pct, tokens, size = context_from(payload)
    if s["session_id"] is None and sid:
        s["session_id"] = sid
    s["ctx_pct"] = pct
    s["ctx_tokens"] = tokens
    if size is not None:
        s["ctx_size"] = size
    s["ctx_at"] = at
    if s["tokens_base"] is None and tokens is not None:
        s["tokens_base"] = tokens
    return True


def format_statusline(agent: str, s: dict, limits: dict | None) -> str:
    if s["relay"].get("phase") in RELAYING_PHASES:
        return f"{agent} · relaying"
    pct, tokens = s["ctx_pct"], s["ctx_tokens"]
    if tokens is not None and pct is not None:
        ctx = f"{_k(tokens)} {pct}%"
    elif tokens is not None:
        ctx = _k(tokens)
    elif pct is not None:
        ctx = f"{pct}%"
    else:
        ctx = "?"
    line = f"{agent} · ctx {ctx}"
    if limits:
        line += f" · {_k(limits['soft'])}/{_k(limits['hard'])}"
    return line


# Hooks


def relay_tag(prompt: object) -> str | None:
    """The id in the first [obs-relay <id>] tag anywhere in the prompt, or None."""
    if not isinstance(prompt, str):
        return None
    m = RELAY_TAG.search(prompt)
    return m.group(1) if m else None


def bash_failed(payload: dict) -> bool:
    """Whether a Bash tool call failed. See SPEC.md section 7, "To confirm in M1" 3."""
    if payload.get("hook_event_name") == "PostToolUseFailure":
        return True
    resp = payload.get("tool_response")
    if not isinstance(resp, dict):
        return False
    if resp.get("is_error") is True:
        return True
    for key in ("exit_code", "exitCode", "returncode", "return_code"):
        code = resp.get(key)
        if isinstance(code, int) and not isinstance(code, bool) and code != 0:
            return True
    return False


def _rel_path(path: str, cwd: str | None) -> str:
    root = find_worktree(cwd)
    if root and os.path.isabs(path):
        rel = os.path.relpath(path, root)
        if not rel.startswith(".."):
            return rel
    return path


def apply_hook(s: dict, event: str, payload: dict | None, at: str) -> list[dict]:
    """Change state for one hook call. Returns events to append to events.jsonl."""
    p = payload or {}
    events: list[dict] = []
    s["hook_at"] = at
    sid = p.get("session_id")

    if event == "session-start":
        source = p.get("source")
        if source == "clear":
            if sid and s["session_id"] and s["session_id"] != sid:
                s["prev_session_id"] = s["session_id"]
            s["cleared_at"] = at
            s["ctx_pct"] = None
            s["ctx_tokens"] = None
            s["tokens_base"] = None
            s["reads"] = {}
            s["fails"] = {}
            events.append({"event": "cleared"})
        if source in ("startup", "clear", "resume"):
            _set_state(s, "idle", at)
        if sid:
            s["session_id"] = sid
        return events

    if sid and sid != s["prev_session_id"]:
        s["session_id"] = sid

    if event == "prompt":
        _set_state(s, "busy", at)
        if not SYSTEM_PROMPT.match(p.get("prompt") or ""):
            s["last_prompt_tag"] = relay_tag(p.get("prompt"))
            s["last_prompt_at"] = at
    elif event == "stop":
        _set_state(s, "idle", at)
    elif event == "notification":
        kind = p.get("notification_type")
        if kind in WAITING_TYPES:
            if s["state"] != "waiting":
                events.append({"event": "waiting", "kind": kind})
            _set_state(s, "waiting", at)
        elif kind == "idle_prompt" and s["state"] == "busy":
            _set_state(s, "idle", at)
    elif event == "post-tool":
        if s["state"] == "waiting":
            _set_state(s, "busy", at)
        tool = p.get("tool_name")
        args = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
        if tool == "Read" and isinstance(args.get("file_path"), str):
            key = _rel_path(args["file_path"], p.get("cwd"))
            s["reads"][key] = s["reads"].get(key, 0) + 1
        elif tool == "Bash" and isinstance(args.get("command"), str) and bash_failed(p):
            key = args["command"].strip()[:COMMAND_KEY_MAX]
            s["fails"][key] = s["fails"].get(key, 0) + 1
    return events


# Entry point


def _run(argv: list[str]) -> None:
    found = find_agent()
    if found is None:
        return
    agent, home, source = found

    cmd = argv[0] if argv else ""
    event = argv[1] if cmd == "hook" and len(argv) > 1 else None
    raw = _read_stdin()
    payload = _parse(raw)

    if os.environ.get("OBS_PROBE_DEBUG") == "1":
        record = {
            "ts": _now(),
            "cmd": cmd,
            "event": event,
            "agent": agent,
            "found_via": source,
            "cwd": os.getcwd(),
            "env": {k: os.environ.get(k) for k in ENV_KEYS},
        }
        if payload is not None:
            record["payload"] = payload
        else:
            record["raw"] = raw
        append_line(os.path.join(home, DEBUG_FILE), record)

    at = _now()
    if cmd == "statusline":
        s = st.update_state(home, agent, lambda s: apply_statusline(s, payload, at))
        print(format_statusline(agent, s, read_limits(home)))
    elif cmd == "hook" and event:
        events: list[dict] = []

        def change(s: dict) -> None:
            events.extend(apply_hook(s, event, payload, at))

        st.update_state(home, agent, change)
        for e in events:
            st.append_event(home, agent, e.pop("event"), **e)


def _log_error(argv: list[str]) -> None:
    try:
        found = find_agent()
        if found is None:
            return
        path = os.path.join(found[1], ERROR_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{_now()} obs-probe {' '.join(argv)}\n{traceback.format_exc()}\n")
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        _run(argv)
    except Exception:
        _log_error(argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
