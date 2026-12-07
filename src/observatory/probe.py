"""obs-probe: the entry point Claude Code calls for the status line and hooks.

Standard library only, and fast: it runs on every status line refresh.
Every handler exits 0, even on error. See SPEC.md section 7.

Usage:
    obs-probe statusline
    obs-probe hook <event>

Set OBS_PROBE_DEBUG=1 to append every raw payload to <OBS_HOME>/probe-debug.jsonl.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback

DEBUG_FILE = "probe-debug.jsonl"
ERROR_FILE = "probe-errors.log"
ENV_KEYS = ("OBS_AGENT", "OBS_HOME", "OBS_PROBE_DEBUG")


def _now() -> str:
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t % 1 * 1000):03d}Z"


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


def append_line(path: str, record: dict) -> None:
    """Append one JSON line with a single write() call."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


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


def format_statusline(agent: str, payload: dict | None) -> str:
    pct = None
    if payload:
        pct = (payload.get("context_window") or {}).get("used_percentage")
    shown = "?" if pct is None else f"{round(pct)}%"
    return f"{agent} · ctx {shown}"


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

    if cmd == "statusline":
        print(format_statusline(agent, payload))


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
