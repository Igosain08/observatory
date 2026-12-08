"""obs watch: the dashboard and the relay loop. See SPEC.md sections 8 and 9."""

from __future__ import annotations

import json
import os
import select
import sys
import termios
import time
import tty
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rich import box
from rich.console import Group
from rich.table import Table
from rich.text import Text

from observatory import paths, state, tmux
from observatory import plan as plan_mod
from observatory.relay import RELAYING, AgentInfo, Relay, request_relay, ts

LIMITS_FILE = "limits.json"
PANES_FILE = "panes.json"
PLAN_FILE = "plan.yaml"
STALE_AFTER = 600  # busy or waiting with no hook for this long: "needs you?"
COMMITS_EVERY = 10
EVENT_LINES = 5
SEND_DELAY = 0.2  # M0 found none needed; a small gap costs nothing


# Files


def write_limits(home: Path, limits: dict[str, int], pid: int | None) -> None:
    data = dict(limits)
    if pid is not None:
        data["pid"] = pid
    home.mkdir(parents=True, exist_ok=True)
    tmp = home / f"{LIMITS_FILE}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(data) + "\n")
    os.replace(tmp, home / LIMITS_FILE)


def watch_running(home: Path) -> bool:
    """True if limits.json names a live obs watch process."""
    try:
        pid = json.loads((home / LIMITS_FILE).read_text()).get("pid")
    except (OSError, ValueError, AttributeError):
        return False
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def load_agents(root: Path) -> tuple[dict, dict[str, AgentInfo]]:
    plan = plan_mod.load_plan(paths.obs_dir(root) / PLAN_FILE)
    try:
        panes = json.loads((paths.obs_dir(root) / PANES_FILE).read_text()).get("agents", {})
    except (OSError, ValueError):
        panes = {}
    agents = {}
    for t in plan.get("tasks") or []:
        name = t["name"]
        agents[name] = AgentInfo(
            name, t["branch"], paths.worktree_path(root, name), panes.get(name)
        )
    return plan, agents


# Dashboard rows


def display_state(s: dict, now: float) -> str:
    phase = s["relay"].get("phase")
    if phase == "failed":
        return "needs you"
    if phase in RELAYING:
        return "relaying"
    if s["relay"].get("stalled"):
        return "needs you"
    st = s.get("state")
    if st in ("busy", "waiting"):
        hook = ts(s.get("hook_at"))
        if hook is not None and now - hook >= STALE_AFTER:
            return "needs you?"
    return st or "-"


STATE_STYLE = {
    "busy": "cyan",
    "idle": "green",
    "waiting": "yellow",
    "relaying": "magenta",
    "needs you?": "bold yellow",
    "needs you": "bold red",
}


def k(tokens: int) -> str:
    return f"{round(tokens / 1000)}k"


def ctx_text(s: dict, limits: dict[str, int]) -> Text:
    tokens, pct = s.get("ctx_tokens"), s.get("ctx_pct")
    if tokens is None:
        return Text(f"{pct}%" if pct is not None else "?", style="dim")
    label = k(tokens) + (f" {pct}%" if pct is not None else "")
    if tokens >= limits["hard"]:
        style = "red"
    elif tokens >= limits["soft"]:
        style = "yellow"
    else:
        style = "green"
    return Text(label, style=style)


def clock_time(value: object) -> str:
    t = ts(value)
    return datetime.fromtimestamp(t).strftime("%H:%M") if t is not None else ""


def last_handoff(s: dict) -> Text:
    r = s["relay"]
    ok = r.get("last_ok")
    if ok is None:
        return Text("-", style="dim")
    when = clock_time(r.get("last"))
    return Text(f"{when} ok", style="green") if ok else Text(f"{when} failed", style="red")


def event_line(e: dict) -> str:
    when = clock_time(e.get("ts")) if e.get("ts") else ""
    extra = " ".join(
        f"{key}={val}" for key, val in e.items() if key not in ("ts", "agent", "event")
    )
    return f"{when} {e.get('agent', '-')} {e.get('event', '?')} {extra}".rstrip()


@dataclass
class Row:
    number: int
    name: str
    branch: str
    state: dict
    commits: int | None


def render(
    rows: list[Row], events: list[dict], limits: dict[str, int], now: float, footer: str
) -> Group:
    table = Table(box=box.SIMPLE_HEAD, pad_edge=False, padding=(0, 1), show_edge=False)
    for col in ("#", "Agent", "Branch", "State", "Ctx", "Relays", "Last handoff", "Commits"):
        table.add_column(col, no_wrap=True)
    for r in rows:
        label = display_state(r.state, now)
        table.add_row(
            str(r.number),
            r.name,
            r.branch,
            Text(label, style=STATE_STYLE.get(label, "")),
            ctx_text(r.state, limits),
            str(r.state["relay"].get("count") or 0),
            last_handoff(r.state),
            "?" if r.commits is None else str(r.commits),
        )
    lines = [Text(event_line(e), style="dim", overflow="ellipsis", no_wrap=True) for e in events]
    return Group(table, *lines, Text(footer, style="dim"))


# Keys


@contextmanager
def keys():
    """Yield a function that returns the keys pressed so far, without blocking."""
    if not sys.stdin.isatty():
        yield lambda timeout: (time.sleep(timeout), "")[1]
        return
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    tty.setcbreak(fd)

    def read(timeout: float) -> str:
        ready, _, _ = select.select([fd], [], [], timeout)
        return os.read(fd, 32).decode(errors="ignore") if ready else ""

    try:
        yield read
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


# The loop


def send_to_pane(pane: str, text: str) -> None:
    tmux.run(["send-keys", "-t", pane, "-l", text])
    time.sleep(SEND_DELAY)
    tmux.run(["send-keys", "-t", pane, "Enter"])


def branch_head(root: Path, branch: str) -> str | None:
    out = paths.git(["rev-parse", "--verify", "--quiet", branch], root, check=False)
    return out.stdout.strip() or None


def commit_count(root: Path, base: str, branch: str) -> int | None:
    out = paths.git(["rev-list", "--count", f"{base}..{branch}"], root, check=False)
    return int(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


@dataclass
class Watch:
    root: Path
    limits: dict[str, int]
    relay_on: bool = True
    continue_on: bool = True
    pending_r: bool = False
    message: str = ""
    commits: dict[str, int | None] = field(default_factory=dict)
    commits_at: float = 0.0

    def __post_init__(self) -> None:
        self.home = paths.obs_dir(self.root).resolve()
        self.plan, self.agents = load_agents(self.root)
        self.names = list(self.agents)
        self.relay = Relay(
            str(self.home), self.agents, self.limits, send=send_to_pane,
            head=lambda b: branch_head(self.root, b),
            relay_on=self.relay_on, continue_on=self.continue_on,
        )  # fmt: skip

    def step(self, now: float) -> None:
        self.relay.relay_on, self.relay.continue_on = self.relay_on, self.continue_on
        if self.relay_on or self.continue_on:
            for name in self.names:
                try:
                    self.relay.tick(name)
                except Exception as e:  # keep the dashboard alive
                    self.message = f"relay error for {name}: {e}"
        if now - self.commits_at >= COMMITS_EVERY:
            base = self.plan.get("base") or "HEAD"
            for name, a in self.agents.items():
                self.commits[name] = commit_count(self.root, base, a.branch)
            self.commits_at = now

    def view(self, now: float) -> Group:
        rows = [
            Row(i + 1, n, self.agents[n].branch, state.read_state(str(self.home), n),
                self.commits.get(n))
            for i, n in enumerate(self.names)
        ]  # fmt: skip
        events = state.read_events(str(self.home))[-EVENT_LINES:]
        if self.pending_r:
            footer = f"relay which agent? 1-{len(self.names)} (other key cancels)"
        else:
            relay = "relay on" if self.relay_on else "relay off"
            cont = "continue on" if self.continue_on else "continue off"
            footer = f"{relay} · {cont} · q quit · r<n> force a relay"
        if self.message:
            footer += f" · {self.message}"
        return render(rows, events, self.limits, now, footer)

    def key(self, ch: str) -> bool:
        """Handle one key. Returns False to quit."""
        if self.pending_r:
            self.pending_r = False
            if ch.isdigit() and 1 <= int(ch) <= len(self.names):
                name = self.names[int(ch) - 1]
                try:
                    self.message = request_relay(str(self.home), name)
                except Exception as e:
                    self.message = str(e)
            else:
                self.message = ""
            return True
        if ch == "q":
            return False
        if ch == "r":
            self.pending_r = True
        return True


def run(
    root: Path, limits: dict[str, int], relay_on: bool = True, continue_on: bool = True
) -> None:
    from rich.live import Live

    w = Watch(root, limits, relay_on=relay_on, continue_on=continue_on)
    write_limits(w.home, limits, os.getpid())
    try:
        with keys() as read, Live(w.view(time.time()), auto_refresh=False) as live:
            running = True
            while running:
                now = time.time()
                w.step(now)
                live.update(w.view(now), refresh=True)
                deadline = now + 1.0
                while running and (left := deadline - time.time()) > 0:
                    for ch in read(left):
                        running = w.key(ch)
                        if not running:
                            break
                    live.update(w.view(time.time()), refresh=True)
    except KeyboardInterrupt:
        pass
    finally:
        write_limits(w.home, limits, None)
