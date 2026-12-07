"""Agent state files and the event log, under the .obs directory.

Standard library only: obs-probe imports this on every status line refresh.
See SPEC.md section 3.

- `<home>/agents/<name>.json`: live state per agent. Every change goes through
  `update_state`, which holds an exclusive lock on `<name>.lock` while it reads,
  changes and rewrites the file, so a status line call and a hook that run at the
  same moment do not lose each other's update. The file itself is written to a
  temp file and renamed into place, so readers never see a half-written file.
- `<home>/events.jsonl`: one JSON object per line, each appended with a single
  write() call.
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
import time
from collections.abc import Callable

AGENTS_DIR = "agents"
EVENTS_FILE = "events.jsonl"

BLANK: dict = {
    "agent": None,
    "session_id": None,
    "prev_session_id": None,
    "state": None,
    "state_at": None,
    "hook_at": None,
    "ctx_pct": None,
    "ctx_tokens": None,
    "ctx_size": None,
    "ctx_at": None,
    "tokens_base": None,
    "cleared_at": None,
    "last_prompt_tag": None,
    "last_prompt_at": None,
    "reads": {},
    "fails": {},
    "relay": {
        "phase": "none",
        "id": None,
        "since": None,
        "count": 0,
        "last": None,
        "last_ok": None,
    },
}


def now() -> str:
    """UTC time as ISO 8601 with milliseconds, e.g. 2026-12-08T14:02:11.123Z."""
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t % 1 * 1000):03d}Z"


def state_path(home: str, agent: str) -> str:
    return os.path.join(home, AGENTS_DIR, f"{agent}.json")


def blank_state(agent: str) -> dict:
    s = copy.deepcopy(BLANK)
    s["agent"] = agent
    return s


def _load(path: str, agent: str) -> dict:
    s = blank_state(agent)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, ValueError):
        return s
    if isinstance(data, dict):
        relay = data.pop("relay", None)
        s.update(data)
        if isinstance(relay, dict):
            s["relay"].update(relay)
    return s


def read_state(home: str, agent: str) -> dict:
    """Return the agent's state, or a blank state if there is no valid file yet."""
    return _load(state_path(home, agent), agent)


def _write_atomic(path: str, data: dict) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def update_state(home: str, agent: str, change: Callable[[dict], object]) -> dict:
    """Apply `change` to the agent's state under a lock and write it back.

    `change` edits the dict in place. If it returns False, nothing is written.
    Returns the state as it is after the call.
    """
    path = state_path(home, agent)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path[: -len(".json")] + ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        s = _load(path, agent)
        if change(s) is not False:
            _write_atomic(path, s)
        return s
    finally:
        os.close(fd)  # closing the descriptor releases the lock


def append_line(path: str, record: dict) -> None:
    """Append one JSON line with a single write() call."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def append_event(home: str, agent: str, event: str, **fields: object) -> dict:
    """Append `{"ts", "agent", "event", **fields}` to events.jsonl and return it."""
    record = {"ts": now(), "agent": agent, "event": event, **fields}
    append_line(os.path.join(home, EVENTS_FILE), record)
    return record


def read_events(home: str) -> list[dict]:
    """All events, oldest first. Lines that do not parse are skipped."""
    out = []
    try:
        with open(os.path.join(home, EVENTS_FILE), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except FileNotFoundError:
        pass
    return out
