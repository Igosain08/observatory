"""The context relay: policy and per-agent state machine. See SPEC.md section 8.

`obs watch` calls `Relay.tick(name)` once a second per agent. Everything that
touches the outside world (the clock, typing into a pane, the branch head, the
STATUS.md file) is passed in, so tests drive it with fakes.

Fields this module keeps in the agent's `relay` dict, besides those in SPEC.md
section 3: `started` (relay start, for the user-typed abort), `tokens_before`,
`status_mtime` (STATUS.md before the handoff), `done_pending` (relay_done not yet
logged) and `force` (set by `obs relay` or the dashboard). For continue prompts:
`nudges` (sent in a row without a new commit), `nudge_at`, `nudge_head` (branch
head when the last one was sent), `nudge_id`, `stalled`, `stalled_at`, and
`paused`, `pause_head` and `user_prompt_at` (a prompt from the user pauses continue
prompts until the next commit).
"""

from __future__ import annotations

import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from observatory import state

IDLE_BEFORE_RELAY = 3  # seconds idle before a relay may start
COOLDOWN = 120  # seconds between relays
HANDOFF_TIMEOUT = 300
CLEAR_TIMEOUT = 30
RESUME_TIMEOUT = 60  # not in the spec, which says only "any timeout"
NUDGE_GAP = 30  # seconds between continue prompts
NUDGE_MAX = 3  # continue prompts in a row without a commit before "needs you"

RELAYING = ("handoff", "clear", "resume")
LAST_STEP_RE = re.compile(r"^\W*Last step:\W*yes\b", re.IGNORECASE | re.MULTILINE)
TASK_DONE_RE = re.compile(r"^\W*Current step:\W*done\b", re.IGNORECASE | re.MULTILINE)
DONE_WHEN_RE = re.compile(r"^\W*Done-when check:\W*pass", re.IGNORECASE | re.MULTILINE)
NOT_LAST_STEP_RE = re.compile(r"^\W*Last step:\W*no\b", re.IGNORECASE | re.MULTILINE)
NEXT_STEP_RE = re.compile(r"^\W*Next step:[ \t*_]*(.*)$", re.IGNORECASE | re.MULTILINE)
NO_NEXT_STEP_RE = re.compile(r"(none|nothing|done|n/?a|-+)(\W|$)", re.IGNORECASE)


def handoff_prompt(rid: str) -> str:
    return (
        f"[obs-relay {rid}] Context is filling up, so you will be restarted fresh. Finish or "
        "pause the current step and commit, then rewrite .work/STATUS.md in under 30 lines: "
        "done, half-done, decisions, the single next step. Replace, do not append. "
        'Reply "handoff done".'
    )


def resume_prompt(rid: str) -> str:
    return (
        f"[obs-relay {rid}] You were restarted with a fresh context. Your brief and STATUS.md "
        "are loaded above. Continue with the next step in STATUS.md."
    )


def continue_prompt(rid: str) -> str:
    return f"[obs-relay {rid}] Continue with the next step in STATUS.md."


# Time


def iso(t: float) -> str:
    stamp = datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{stamp}.{int(t % 1 * 1000):03d}Z"


def ts(value: object) -> float | None:
    """Epoch seconds from an ISO time written by state.now() or iso(); None if absent."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# Policy (rules 1 to 6)


def decide(
    s: dict,
    limits: dict[str, int],
    commit_since_check: bool,
    last_step: bool,
    force: bool = False,
) -> str | None:
    """The reason to relay now (hard, soft+commit, soft+reads, soft+fails, forced) or None."""
    tokens = s.get("ctx_tokens")
    if s.get("state") != "idle" or tokens is None:  # rule 1
        return None
    if force:  # obs relay skips rules 2 to 6
        return "forced"
    if last_step:  # rule 2
        return None
    base = s.get("tokens_base")
    if base is None or tokens - base < limits["min_growth"]:  # rule 3
        return None
    if tokens >= limits["hard"]:  # rule 4
        return "hard"
    if tokens >= limits["soft"]:  # rule 5
        if commit_since_check:
            return "soft+commit"
        if max((s.get("reads") or {}).values(), default=0) >= limits["repeat_reads"]:
            return "soft+reads"
        if max((s.get("fails") or {}).values(), default=0) >= limits["repeat_fails"]:
            return "soft+fails"
    return None  # rule 6


# Files in the worktree


def status_file(worktree: Path) -> Path:
    return worktree / ".work" / "STATUS.md"


def status_mtime(worktree: Path) -> int | None:
    try:
        return os.stat(status_file(worktree)).st_mtime_ns
    except OSError:
        return None


def is_last_step(worktree: Path) -> bool:
    try:
        return bool(LAST_STEP_RE.search(status_file(worktree).read_text()))
    except OSError:
        return False


def finished(worktree: Path) -> str | None:
    """Why the agent needs no continue prompt (from STATUS.md), or None."""
    try:
        text = status_file(worktree).read_text()
    except OSError:
        return None
    if TASK_DONE_RE.search(text):
        return "task done"
    if LAST_STEP_RE.search(text):
        return "last step"
    if DONE_WHEN_RE.search(text) and not steps_remain(text):
        return "done-when passing"
    return None


def steps_remain(text: str) -> bool:
    """True if STATUS.md still lists work: "Last step: no", or a real "Next step".

    A passing done-when check after an early step does not stop continue prompts
    (seen in the M6 demo: an agent set "passing" after step 1 of 2 and stopped).
    """
    if NOT_LAST_STEP_RE.search(text):
        return True
    m = NEXT_STEP_RE.search(text)
    return bool(m and m.group(1).strip() and not NO_NEXT_STEP_RE.match(m.group(1).strip()))


# Requests from outside obs watch


class RelayError(Exception):
    pass


def request_relay(home: str, agent: str) -> str:
    """Ask obs watch to relay `agent` at its next idle. Returns what happened."""
    result: dict = {}

    def change(s: dict) -> object:
        r = s["relay"]
        if r.get("phase") in RELAYING:
            result["error"] = f"{agent} is already relaying (phase {r['phase']})"
            return False
        result["was"] = r.get("phase")
        r["force"] = True
        if r.get("phase") == "failed":
            r["phase"] = "none"
            r["since"] = None
        return True

    state.update_state(home, agent, change)
    if "error" in result:
        raise RelayError(result["error"])
    if result["was"] == "failed":
        return f"{agent}: reset from failed; relay requested"
    return f"{agent}: relay requested"


# The state machine


@dataclass
class AgentInfo:
    name: str
    branch: str
    worktree: Path
    pane: str | None


@dataclass
class _Memory:
    """What the relay remembers between ticks, only in this process."""

    state: str | None = None
    state_at: str | None = None
    head: str | None = None
    commit: bool = False
    cooldown_until: float = 0.0
    started: bool = False


@dataclass
class Relay:
    home: str
    agents: dict[str, AgentInfo]
    limits: dict[str, int]
    send: Callable[[str, str], None]  # (pane, text): type text and press Enter
    head: Callable[[str], str | None]  # branch -> commit id
    clock: Callable[[], float] = time.time
    relay_on: bool = True  # --no-relay: no relays from the policy (`obs relay` still works)
    continue_on: bool = True  # --no-continue: no continue prompts
    mem: dict[str, _Memory] = field(default_factory=dict)

    def tick(self, name: str) -> str:
        """Advance one agent by one step. Returns its relay phase afterwards."""
        info = self.agents[name]
        s = state.read_state(self.home, name)
        now = self.clock()
        self._observe(info, s)
        phase = s["relay"].get("phase") or "none"
        if info.pane is None:
            return phase
        handler = getattr(self, f"_phase_{phase}", None)
        if handler is not None:
            handler(info, s, now)
        return state.read_state(self.home, name)["relay"].get("phase") or "none"

    # Commit check: at each busy -> idle change, has the branch head moved?

    def _observe(self, info: AgentInfo, s: dict) -> None:
        m = self.mem.setdefault(info.name, _Memory())
        if not m.started:
            m.started = True
            m.head = self.head(info.branch)
        elif s["state"] == "idle" and (m.state != "idle" or m.state_at != s["state_at"]):
            head = self.head(info.branch)
            m.commit = head is not None and head != m.head
            m.head = head
        m.state, m.state_at = s["state"], s["state_at"]

    # Helpers

    def _update(self, name: str, **fields: object) -> None:
        def change(s: dict) -> None:
            s["relay"].update(fields)

        state.update_state(self.home, name, change)

    def _log(self, name: str, event: str, **fields: object) -> None:
        state.append_event(self.home, name, event, **fields)

    def _type(self, info: AgentInfo, text: str) -> str | None:
        """Type into the agent's pane. Returns an error message on failure."""
        try:
            self.send(info.pane, text)
        except Exception as e:  # tmux gone, pane closed
            return f"could not type into pane {info.pane}: {e}"
        return None

    def _fail(self, info: AgentInfo, s: dict, now: float, reason: str) -> None:
        self._update(
            info.name, phase="failed", since=iso(now), last=iso(now), last_ok=False,
            force=False,
        )  # fmt: skip
        self._log(info.name, "relay_failed", id=s["relay"].get("id"), reason=reason)

    def _user_typed(self, s: dict) -> bool:
        r = s["relay"]
        started = ts(r.get("started"))
        at = ts(s.get("last_prompt_at"))
        return (
            started is not None and at is not None and at > started
            and s.get("last_prompt_tag") != r.get("id")
        )  # fmt: skip

    def _abort(self, info: AgentInfo, s: dict, now: float) -> None:
        self._update(info.name, phase="none", since=None, force=False)
        self.mem[info.name].cooldown_until = now + COOLDOWN
        self._log(info.name, "relay_aborted", id=s["relay"].get("id"), reason="user typed")

    def _tagged_prompt_since(self, s: dict, since: float) -> float | None:
        """Time of the last prompt carrying this relay's tag, if after `since`."""
        at = ts(s.get("last_prompt_at"))
        if s.get("last_prompt_tag") == s["relay"].get("id") and at is not None and at >= since:
            return at
        return None

    # Phases

    def _phase_none(self, info: AgentInfo, s: dict, now: float) -> None:
        r = s["relay"]
        if r.get("done_pending") and s.get("ctx_tokens") is not None:
            self._update(info.name, done_pending=False)
            self._log(
                info.name, "relay_done", id=r.get("id"),
                tokens_before=r.get("tokens_before"), tokens_after=s["ctx_tokens"],
            )  # fmt: skip
        force = bool(r.get("force"))
        idle_since = ts(s.get("state_at"))
        if s.get("state") != "idle" or idle_since is None or now - idle_since < IDLE_BEFORE_RELAY:
            return
        m = self.mem[info.name]
        last = ts(r.get("last"))
        cooling = (last is not None and now - last <= COOLDOWN) or now < m.cooldown_until
        # The cooldown holds back relays, not continue prompts.
        if force or (self.relay_on and not cooling):
            reason = decide(s, self.limits, m.commit, is_last_step(info.worktree), force)
            if reason is not None:
                return self._start(info, s, now, reason)
        if self.continue_on:
            self._maybe_continue(info, s, now)

    def _maybe_continue(self, info: AgentInfo, s: dict, now: float) -> None:
        """Type a continue prompt into an idle agent that has more steps to do."""
        r = s["relay"]
        if s.get("last_prompt_at") is None:  # still starting up
            return
        head = self.head(info.branch)
        if s.get("last_prompt_tag") is None and s["last_prompt_at"] != r.get("user_prompt_at"):
            # The user typed into the pane: leave the agent to them until it commits.
            self._update(
                info.name, paused=True, pause_head=head, user_prompt_at=s["last_prompt_at"],
                stalled=False, stalled_at=None, nudges=0,
            )  # fmt: skip
            self._log(info.name, "continue_paused", reason="user prompt")
            return
        if r.get("paused"):
            if head == r.get("pause_head"):
                return
            self._update(info.name, paused=False, pause_head=None, nudges=0, nudge_head=head)
            self._log(info.name, "continue_resumed", reason="new commit")
            r = state.read_state(self.home, info.name)["relay"]
        if r.get("stalled"):
            if head == r.get("nudge_head"):
                return
            self._update(info.name, stalled=False, stalled_at=None, nudges=0, nudge_head=head)
            self._log(info.name, "unstalled")
            r = state.read_state(self.home, info.name)["relay"]
        if finished(info.worktree):
            return
        last = ts(r.get("nudge_at"))
        if last is not None and now - last < NUDGE_GAP:
            return
        nudges = r.get("nudges") or 0
        if head != r.get("nudge_head"):
            nudges = 0  # a new commit since the last continue prompt
        if nudges >= NUDGE_MAX:
            self._update(info.name, stalled=True, stalled_at=iso(now))
            self._log(
                info.name, "stalled", nudges=nudges,
                reason=f"{nudges} continue prompts without a new commit",
            )  # fmt: skip
            return
        rid = secrets.token_hex(2)
        self._update(info.name, nudges=nudges + 1, nudge_at=iso(now), nudge_head=head, nudge_id=rid)
        self._log(info.name, "continue", id=rid, n=nudges + 1)
        error = self._type(info, continue_prompt(rid))
        if error:
            self._update(info.name, stalled=True, stalled_at=iso(now))
            self._log(info.name, "stalled", nudges=nudges + 1, reason=error)

    def _start(self, info: AgentInfo, s: dict, now: float, reason: str) -> None:
        rid = secrets.token_hex(2)
        self._update(
            info.name, phase="handoff", id=rid, since=iso(now), started=iso(now),
            tokens_before=s["ctx_tokens"], status_mtime=status_mtime(info.worktree),
            force=False, done_pending=False,
        )  # fmt: skip
        self._log(
            info.name, "relay_start", id=rid, reason=reason,
            tokens_before=s["ctx_tokens"], ctx_pct=s.get("ctx_pct"),
        )  # fmt: skip
        self.mem[info.name].commit = False
        error = self._type(info, handoff_prompt(rid))
        if error:
            s = state.read_state(self.home, info.name)
            self._fail(info, s, now, error)

    def _phase_handoff(self, info: AgentInfo, s: dict, now: float) -> None:
        if self._user_typed(s):
            return self._abort(info, s, now)
        r = s["relay"]
        since = ts(r.get("since")) or now
        prompt_at = self._tagged_prompt_since(s, since)
        idle_at = ts(s.get("state_at"))
        if prompt_at is not None and s["state"] == "idle" and idle_at and idle_at > prompt_at:
            if status_mtime(info.worktree) == r.get("status_mtime"):
                return self._fail(info, s, now, "STATUS.md unchanged after handoff")
            try:
                size = status_file(info.worktree).stat().st_size
            except OSError:
                size = None
            self._log(info.name, "handoff_ok", id=r.get("id"), status_bytes=size)
            self._update(info.name, phase="clear", since=iso(now))
            error = self._type(info, "/clear")
            if error:
                self._fail(info, s, now, error)
            return
        if now - since > HANDOFF_TIMEOUT:
            self._fail(info, s, now, "handoff timed out after 5 minutes")

    def _phase_clear(self, info: AgentInfo, s: dict, now: float) -> None:
        if self._user_typed(s):
            return self._abort(info, s, now)
        since = ts(s["relay"].get("since")) or now
        cleared = ts(s.get("cleared_at"))
        if cleared is not None and cleared > since:
            self._update(info.name, phase="resume", since=iso(now))
            error = self._type(info, resume_prompt(s["relay"]["id"]))
            if error:
                self._fail(info, s, now, error)
            return
        if now - since > CLEAR_TIMEOUT:
            self._fail(info, s, now, "/clear not seen within 30 s")

    def _phase_resume(self, info: AgentInfo, s: dict, now: float) -> None:
        if self._user_typed(s):
            return self._abort(info, s, now)
        r = s["relay"]
        since = ts(r.get("since")) or now
        if self._tagged_prompt_since(s, since) is not None:
            self._update(
                info.name, phase="none", since=None, count=(r.get("count") or 0) + 1,
                last=iso(now), last_ok=True, done_pending=True,
            )  # fmt: skip
            self._log(info.name, "resumed", id=r.get("id"))
            self.mem[info.name].commit = False
            return
        if now - since > RESUME_TIMEOUT:
            self._fail(info, s, now, "resume prompt not seen within 60 s")

    def _phase_failed(self, info: AgentInfo, s: dict, now: float) -> None:
        """Wait for `obs relay` or the dashboard; request_relay moves it to none."""
