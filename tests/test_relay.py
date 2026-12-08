"""The relay state machine, driven with fake state files, a fake clock and a fake tmux.

Hooks and status line updates go through the real probe handlers, so the state
files look exactly as they would in a live session.
"""

import os

import pytest

from observatory import probe, state
from observatory.relay import (
    CLEAR_TIMEOUT,
    COOLDOWN,
    HANDOFF_TIMEOUT,
    NUDGE_GAP,
    NUDGE_MAX,
    RESUME_TIMEOUT,
    AgentInfo,
    Relay,
    RelayError,
    continue_prompt,
    decide,
    finished,
    handoff_prompt,
    is_last_step,
    iso,
    request_relay,
    resume_prompt,
    ts,
)

LIMITS = {
    "min_growth": 15_000, "soft": 50_000, "hard": 60_000, "repeat_reads": 3, "repeat_fails": 3
}
START = """Current step: 1
Next step: 2
Last step: no
"""


class Harness:
    def __init__(self, tmp_path, pane="%1"):
        self.home = str(tmp_path / ".obs")
        self.wt = tmp_path / "wt"
        (self.wt / ".work").mkdir(parents=True)
        self.status = self.wt / ".work" / "STATUS.md"
        self.status.write_text(START)
        os.utime(self.status, ns=(1_000_000_000, 1_000_000_000))
        self.t = 1_800_000_000.0
        self.sent: list[tuple[str, str]] = []
        self.heads = {"obs/a": "c1"}
        self.fail_send = False
        info = AgentInfo("a", "obs/a", self.wt, pane)
        self.relay = Relay(
            self.home, {"a": info}, LIMITS, send=self.send,
            head=lambda b: self.heads.get(b), clock=lambda: self.t,
        )  # fmt: skip

    def send(self, pane, text):
        if self.fail_send:
            raise RuntimeError("no such pane")
        self.sent.append((pane, text))

    # The agent's side, through the real probe handlers

    def hook(self, event, **payload):
        at = iso(self.t)
        state.update_state(self.home, "a", lambda s: probe.apply_hook(s, event, payload, at))

    def prompt(self, text):
        self.hook("prompt", prompt=text, session_id="s1")

    def statusline(self, tokens, session_id="s1"):
        payload = {
            "session_id": session_id,
            "context_window": {
                "total_input_tokens": tokens,
                "used_percentage": None if tokens == 0 else tokens // 10_000,
                "context_window_size": 1_000_000,
            },
        }
        at = iso(self.t)
        state.update_state(self.home, "a", lambda s: probe.apply_statusline(s, payload, at))

    def turn(self, tokens, then_wait=4, prompt="[obs-relay start] Read your brief"):
        """The agent works one turn and ends idle with `tokens` in context.

        The default prompt is launch's tagged start prompt; see user_turn.
        """
        self.prompt(prompt)
        self.advance(1)
        self.statusline(tokens)
        self.hook("stop", session_id="s1")
        self.advance(then_wait)

    def user_turn(self, tokens, text="please also handle X", then_wait=4):
        """The user types into the pane (no tag) and the agent answers."""
        self.turn(tokens, then_wait=then_wait, prompt=text)

    def answer(self, tokens, then_wait=4):
        """The agent works one turn in reply to the last thing the relay typed."""
        self.prompt(self.sent[-1][1])
        self.advance(1)
        self.statusline(tokens)
        self.hook("stop", session_id="s1")
        self.advance(then_wait)

    def start(self, base=40_000):
        self.hook("session-start", source="startup", session_id="s1")
        self.statusline(base)
        self.tick()  # watch sees the agent for the first time

    # The relay's side

    def advance(self, seconds):
        self.t += seconds

    def tick(self):
        return self.relay.tick("a")

    @property
    def s(self):
        return state.read_state(self.home, "a")

    @property
    def phase(self):
        return self.s["relay"]["phase"]

    def events(self, *names):
        evs = [e for e in state.read_events(self.home) if e["event"] != "cleared"]
        return [e for e in evs if not names or e["event"] in names]

    def touch_status(self, text="Current step: 2\nNext step: 3\nLast step: no\n"):
        self.status.write_text(text)
        os.utime(self.status, ns=(2_000_000_000, 2_000_000_000))


@pytest.fixture
def h(tmp_path):
    return Harness(tmp_path)


def agent(**kw):
    s = state.blank_state("a")
    s.update({"state": "idle", "ctx_tokens": 52_000, "tokens_base": 30_000})
    s.update(kw)
    return s


# Policy


def test_decide_rule_1_busy_waiting_unknown():
    assert decide(agent(state="busy"), LIMITS, True, False) is None
    assert decide(agent(state="waiting"), LIMITS, True, False) is None
    assert decide(agent(ctx_tokens=None), LIMITS, True, False) is None
    assert decide(agent(state="busy"), LIMITS, True, False, force=True) is None


def test_decide_rule_2_last_step():
    assert decide(agent(ctx_tokens=70_000), LIMITS, True, last_step=True) is None
    assert decide(agent(ctx_tokens=70_000), LIMITS, True, last_step=True, force=True) == "forced"


def test_decide_rule_3_min_growth():
    s = agent(ctx_tokens=70_000, tokens_base=56_000)  # grew 14k < 15k
    assert decide(s, LIMITS, True, False) is None
    s["tokens_base"] = 55_000
    assert decide(s, LIMITS, True, False) == "hard"
    assert decide(agent(tokens_base=None), LIMITS, True, False) is None
    assert decide(agent(ctx_tokens=1_000, tokens_base=None), LIMITS, False, False, True) == "forced"


def test_decide_rule_4_hard_beats_soft():
    assert decide(agent(ctx_tokens=60_000), LIMITS, False, False) == "hard"
    assert decide(agent(ctx_tokens=60_000), LIMITS, True, False) == "hard"


def test_decide_rule_5_soft_needs_a_trigger():
    assert decide(agent(), LIMITS, False, False) is None  # rule 6
    assert decide(agent(), LIMITS, True, False) == "soft+commit"
    reads = agent(reads={"x.py": 3, "y.py": 1})
    assert decide(reads, LIMITS, False, False) == "soft+reads"
    assert decide(agent(reads={"x.py": 2}), LIMITS, False, False) is None
    fails = agent(fails={"pytest": 3})
    assert decide(fails, LIMITS, False, False) == "soft+fails"
    both = agent(reads={"x.py": 5}, fails={"pytest": 5})
    assert decide(both, LIMITS, True, False) == "soft+commit"
    assert decide(both, LIMITS, False, False) == "soft+reads"


def test_decide_below_soft():
    assert decide(agent(ctx_tokens=49_000, tokens_base=20_000), LIMITS, True, False) is None


def test_is_last_step(tmp_path):
    (tmp_path / ".work").mkdir()
    status = tmp_path / ".work" / "STATUS.md"
    assert is_last_step(tmp_path) is False  # no file
    for text, want in [
        ("Last step: no\n", False),
        ("Last step: yes\n", True),
        ("- Last step: **Yes**\n", True),
        ("Not the last step: yes\n", False),
        ("Last step: yesterday\n", False),
    ]:
        status.write_text(text)
        assert is_last_step(tmp_path) is want, text


def test_prompts_are_tagged_one_line_short():
    for p in (handoff_prompt("3f9a"), resume_prompt("3f9a")):
        assert p.startswith("[obs-relay 3f9a] ")
        assert "\n" not in p and len(p) < 300
        assert probe.relay_tag(p) == "3f9a"


def test_iso_round_trip():
    t = 1_800_000_000.25
    assert ts(iso(t)) == pytest.approx(t, abs=0.001)
    assert ts(state.now()) is not None
    assert ts(None) is None and ts("nonsense") is None


# The full relay


def test_full_relay(h):
    h.start()
    h.turn(61_000)
    assert h.tick() == "handoff"
    rid = h.s["relay"]["id"]
    assert len(rid) == 4 and int(rid, 16) >= 0
    assert h.sent == [("%1", handoff_prompt(rid))]
    (start,) = h.events()
    assert start["event"] == "relay_start" and start["reason"] == "hard"
    assert start["tokens_before"] == 61_000 and start["id"] == rid

    # The agent works on the handoff.
    h.prompt(handoff_prompt(rid))
    h.advance(1)
    assert h.tick() == "handoff"
    h.touch_status()
    h.advance(20)
    h.hook("stop", session_id="s1")
    h.advance(1)
    assert h.tick() == "clear"
    assert h.sent[-1] == ("%1", "/clear")
    ok = h.events("handoff_ok")[0]
    assert ok["status_bytes"] == len("Current step: 2\nNext step: 3\nLast step: no\n")

    h.advance(1)
    assert h.tick() == "clear"  # no SessionStart yet
    h.hook("session-start", source="clear", session_id="s2")
    h.advance(1)
    assert h.tick() == "resume"
    assert h.sent[-1] == ("%1", resume_prompt(rid))

    h.advance(1)
    assert h.tick() == "resume"
    h.hook("prompt", prompt=resume_prompt(rid), session_id="s2")
    h.advance(1)
    assert h.tick() == "none"
    r = h.s["relay"]
    assert r["count"] == 1 and r["last_ok"] is True and r["done_pending"] is True
    assert h.events("resumed")[0]["id"] == rid
    assert h.events("relay_done") == []  # tokens not known yet

    h.advance(5)
    h.statusline(0, session_id="s2")  # before the first response: unknown
    h.tick()
    assert h.events("relay_done") == []
    h.statusline(42_000, session_id="s2")
    h.tick()
    (done,) = h.events("relay_done")
    assert done["tokens_before"] == 61_000 and done["tokens_after"] == 42_000
    assert done["id"] == rid
    assert [e["event"] for e in h.events()] == [
        "relay_start", "handoff_ok", "resumed", "relay_done",
    ]  # fmt: skip
    h.tick()
    assert len(h.events("relay_done")) == 1  # logged once
    assert len(h.sent) == 3


def test_waits_three_seconds_idle(h):
    h.start()
    h.turn(61_000, then_wait=2)
    assert h.tick() == "none" and h.sent == []
    h.advance(1)
    assert h.tick() == "handoff"


def test_never_acts_on_busy_or_waiting(h):
    h.start()
    h.turn(61_000, then_wait=0)
    h.prompt("more")
    h.advance(30)
    assert h.tick() == "none"
    h.hook("notification", notification_type="permission_prompt", session_id="s1")
    h.advance(30)
    assert h.tick() == "none" and h.sent == []


def test_cooldown_between_relays(h):
    h.start()
    state.update_state(h.home, "a", lambda s: s["relay"].update(last=iso(h.t)))
    h.turn(61_000)  # 5 s after the last relay
    assert h.tick() == "none"
    h.advance(COOLDOWN - 6)  # 119 s
    assert h.tick() == "none"
    h.advance(2)  # 121 s
    assert h.tick() == "handoff"


def test_soft_needs_a_commit_since_last_check(h):
    h.start(base=30_000)  # leave room for the 15k minimum growth
    h.turn(52_000)
    assert h.tick() == "none"  # soft, no commit
    h.heads["obs/a"] = "c2"
    h.turn(53_000)  # the head moved during this turn
    assert h.tick() == "handoff"
    assert h.events("relay_start")[0]["reason"] == "soft+commit"


def test_commit_check_once_per_turn(h):
    h.start(base=30_000)  # leave room for the 15k minimum growth
    h.heads["obs/a"] = "c2"
    h.turn(45_000)  # commit seen at this check, but under soft
    h.tick()
    h.turn(52_000)  # no new commit since the previous check
    assert h.tick() == "none"


def test_commit_check_catches_turn_between_polls(h):
    h.start(base=30_000)  # leave room for the 15k minimum growth
    h.turn(45_000)
    h.tick()
    # A whole busy -> idle turn happens between two polls.
    h.heads["obs/a"] = "c2"
    h.turn(52_000)
    assert h.tick() == "handoff"


def test_soft_reads_trigger(h):
    h.start(base=30_000)  # leave room for the 15k minimum growth
    for _ in range(3):
        h.hook("post-tool", tool_name="Read", tool_input={"file_path": "x.py"}, session_id="s1")
    h.turn(52_000)
    assert h.tick() == "handoff"
    assert h.events("relay_start")[0]["reason"] == "soft+reads"


def test_last_step_blocks_relay(h):
    h.status.write_text("Current step: 2\nLast step: yes\n")
    h.start()
    h.turn(70_000)
    assert h.tick() == "none"


def test_handoff_timeout(h):
    h.start()
    h.turn(61_000)
    h.tick()
    h.prompt(handoff_prompt(h.s["relay"]["id"]))
    h.advance(HANDOFF_TIMEOUT)
    assert h.tick() == "handoff"
    h.advance(2)
    assert h.tick() == "failed"
    r = h.s["relay"]
    assert r["last_ok"] is False and r["count"] == 0
    assert h.events("relay_failed")[0]["reason"] == "handoff timed out after 5 minutes"
    # A failed handoff is never cleared, and the relay waits for the user.
    h.hook("stop", session_id="s1")
    h.advance(COOLDOWN * 2)
    assert h.tick() == "failed"
    assert [t for _, t in h.sent if t == "/clear"] == []


def test_handoff_status_unchanged(h):
    h.start()
    h.turn(61_000)
    h.tick()
    h.prompt(handoff_prompt(h.s["relay"]["id"]))
    h.advance(10)
    h.hook("stop", session_id="s1")
    h.advance(1)
    assert h.tick() == "failed"
    assert h.events("relay_failed")[0]["reason"] == "STATUS.md unchanged after handoff"
    assert "/clear" not in [t for _, t in h.sent]


def to_clear(h):
    h.start()
    h.turn(61_000)
    h.tick()
    rid = h.s["relay"]["id"]
    h.prompt(handoff_prompt(rid))
    h.touch_status()
    h.advance(5)
    h.hook("stop", session_id="s1")
    h.advance(1)
    assert h.tick() == "clear"
    return rid


def test_clear_timeout(h):
    to_clear(h)
    h.advance(CLEAR_TIMEOUT)
    assert h.tick() == "clear"
    h.advance(1)
    assert h.tick() == "failed"
    assert h.events("relay_failed")[0]["reason"] == "/clear not seen within 30 s"


def test_resume_timeout(h):
    to_clear(h)
    h.advance(1)
    h.hook("session-start", source="clear", session_id="s2")
    h.advance(1)
    assert h.tick() == "resume"
    h.advance(RESUME_TIMEOUT + 1)
    assert h.tick() == "failed"
    assert h.events("relay_failed")[0]["reason"] == "resume prompt not seen within 60 s"


def test_user_typed_during_handoff_aborts(h):
    h.start()
    h.turn(61_000)
    h.tick()
    h.advance(1)
    h.prompt("actually, stop and fix the bug first")
    h.advance(1)
    assert h.tick() == "none"
    (ab,) = h.events("relay_aborted")
    assert ab["reason"] == "user typed"
    assert h.s["relay"]["count"] == 0 and h.s["relay"]["last_ok"] is None
    # The user's turn ends; the relay waits out the cooldown before trying again.
    h.hook("stop", session_id="s1")
    h.advance(10)
    assert h.tick() == "none"
    h.advance(COOLDOWN)
    assert h.tick() == "handoff"


def test_user_typed_during_clear_aborts(h):
    to_clear(h)
    h.prompt("wait, one more thing")
    h.advance(1)
    assert h.tick() == "none"
    assert len(h.events("relay_aborted")) == 1


def test_user_typed_before_relay_does_not_abort(h):
    h.start()
    h.prompt("an earlier prompt from the user")
    h.advance(1)
    h.statusline(61_000)
    h.hook("stop", session_id="s1")
    h.advance(4)
    assert h.tick() == "handoff"
    h.advance(1)
    assert h.tick() == "handoff"


def test_forced_relay_skips_policy(h):
    h.start()
    h.turn(41_000)
    assert h.tick() == "none"
    assert request_relay(h.home, "a") == "a: relay requested"
    assert h.tick() == "handoff"
    assert h.events("relay_start")[0]["reason"] == "forced"
    assert h.s["relay"]["force"] is False


def test_forced_relay_waits_for_idle(h):
    h.start()
    h.prompt("work")
    request_relay(h.home, "a")
    h.advance(10)
    assert h.tick() == "none"
    h.statusline(41_000)
    h.hook("stop", session_id="s1")
    h.advance(3)
    assert h.tick() == "handoff"


def test_forced_relay_from_failed(h):
    to_clear(h)
    h.advance(CLEAR_TIMEOUT + 1)
    assert h.tick() == "failed"
    assert request_relay(h.home, "a") == "a: reset from failed; relay requested"
    assert h.phase == "none"
    h.advance(1)
    assert h.tick() == "handoff"  # cooldown skipped for a forced relay
    assert h.events("relay_start")[-1]["reason"] == "forced"


def test_request_refused_while_relaying(h):
    h.start()
    h.turn(61_000)
    h.tick()
    with pytest.raises(RelayError, match="already relaying"):
        request_relay(h.home, "a")


def test_send_failure_fails_relay(h):
    h.start()
    h.turn(61_000)
    h.fail_send = True
    assert h.tick() == "failed"
    reason = h.events("relay_failed")[0]["reason"]
    assert reason.startswith("could not type into pane %1")


def test_no_pane_no_relay(tmp_path):
    h = Harness(tmp_path, pane=None)
    h.start()
    h.turn(70_000)
    assert h.tick() == "none" and h.sent == []


# Continue prompts


def test_finished(tmp_path):
    (tmp_path / ".work").mkdir()
    status = tmp_path / ".work" / "STATUS.md"
    assert finished(tmp_path) is None  # no file
    for text, want in [
        (START + "Done-when check: not passing yet\n", None),
        ("Current step: done\n", "task done"),
        ("Current step: done. Tests pass\n", "task done"),
        ("Done-when check: passing\n", "done-when passing"),
        ("Done-when check: passes (20 tests)\n", "done-when passing"),
        ("Next step: none - ready to merge\nDone-when check: passing\n", "done-when passing"),
        ("Next step: none (waiting for merge)\nDone-when check: passing\n", "done-when passing"),
        ("Next step: -\nLast step: yes\nDone-when check: passing\n", "last step"),
        # Passing, but STATUS.md still lists work: keep sending continue prompts.
        (
            "Current step: 1 of 2 done (notes/cli.py and tests/test_cli.py)\n"
            "Next step: 2 - document the CLI in README.md\n"
            "Last step: no\nDone-when check: passing\n",
            None,
        ),
        ("Next step: write the docs\nDone-when check: passing\n", None),
        ("Last step: no\nNext step: none\nDone-when check: passing\n", None),
        ("Last step: yes\n", "last step"),
    ]:
        status.write_text(text)
        assert finished(tmp_path) == want, text


def test_continue_after_a_step(h):
    h.start()
    h.turn(45_000)
    assert h.tick() == "none"
    (pane, text) = h.sent[-1]
    rid = h.s["relay"]["nudge_id"]
    assert pane == "%1" and text == continue_prompt(rid)
    assert text.startswith(f"[obs-relay {rid}] ") and probe.relay_tag(text) == rid
    (ev,) = h.events("continue")
    assert ev["id"] == rid and ev["n"] == 1
    # The agent's next prompt carries the tag, so it is not mistaken for the user.
    h.prompt(text)
    assert h.s["last_prompt_tag"] == rid


def test_no_continue_during_startup(h):
    h.start()
    h.advance(30)
    assert h.tick() == "none" and h.sent == []


def test_no_continue_before_three_seconds_idle(h):
    h.start()
    h.turn(45_000, then_wait=2)
    h.tick()
    assert h.sent == []


@pytest.mark.parametrize(
    "status",
    [
        "Current step: done\n",
        "Next step: none\nDone-when check: passing\n",
        "Last step: yes\n",
    ],
)
def test_no_continue_when_finished(h, status):
    h.start()
    h.status.write_text(status)
    h.turn(45_000)
    h.advance(NUDGE_GAP * 5)
    h.tick()
    assert h.sent == [] and h.events("continue") == []


def test_relay_comes_before_continue(h):
    h.start()
    h.turn(61_000)
    assert h.tick() == "handoff"
    assert len(h.sent) == 1 and h.sent[0][1].startswith("[obs-relay ")
    assert "Context is filling up" in h.sent[0][1] and h.events("continue") == []


def test_no_relay_still_continues(h):
    """--no-relay: past the hard limit the agent gets a continue prompt, not a relay."""
    h.relay.relay_on = False
    h.start()
    h.turn(250_000)
    assert h.tick() == "none"
    assert h.events("relay_start") == []
    assert h.sent[-1][1] == continue_prompt(h.s["relay"]["nudge_id"])


def test_no_relay_still_obeys_obs_relay(h):
    h.relay.relay_on = False
    h.start()
    h.turn(45_000)
    request_relay(h.home, "a")
    assert h.tick() == "handoff"
    assert h.events("relay_start")[0]["reason"] == "forced"


def test_no_continue_still_relays(h):
    h.relay.continue_on = False
    h.start()
    h.turn(45_000)
    assert h.tick() == "none" and h.sent == []
    h.turn(61_000)
    assert h.tick() == "handoff"
    assert h.events("continue") == []


def test_continue_gap(h):
    h.start()
    h.turn(45_000)
    h.tick()
    assert len(h.sent) == 1
    h.advance(NUDGE_GAP - 1)  # the prompt never arrived; the agent stays idle
    h.tick()
    assert len(h.sent) == 1
    h.advance(1)
    h.tick()
    assert len(h.sent) == 2 and h.events("continue")[-1]["n"] == 2


def test_relay_cooldown_does_not_hold_back_continue(h):
    h.start()
    state.update_state(h.home, "a", lambda s: s["relay"].update(last=iso(h.t)))
    h.turn(45_000)
    h.tick()
    assert len(h.events("continue")) == 1


def nudge_until_stalled(h, tokens=45_000):
    for i in range(NUDGE_MAX):
        h.tick()
        assert h.events("continue")[-1]["n"] == i + 1
        h.advance(NUDGE_GAP)
        h.answer(tokens)  # works, but commits nothing
        tokens += 500


def test_stall_after_three_continues_without_a_commit(h):
    h.start()
    h.turn(45_000)
    nudge_until_stalled(h)
    sent = len(h.sent)
    h.tick()
    assert len(h.sent) == sent  # no fourth continue
    (ev,) = h.events("stalled")
    assert ev["nudges"] == NUDGE_MAX and ev["reason"] == "3 continue prompts without a new commit"
    assert h.s["relay"]["stalled"] is True
    h.advance(NUDGE_GAP * 10)
    h.tick()
    assert len(h.sent) == sent and len(h.events("stalled")) == 1


def test_commit_resets_continue_count(h):
    h.start()
    h.turn(45_000)
    for _ in range(NUDGE_MAX - 1):
        h.tick()
        h.advance(NUDGE_GAP)
        h.answer(45_000)
    h.tick()  # third continue
    h.advance(NUDGE_GAP)
    h.heads["obs/a"] = "c2"  # the agent commits during this turn
    h.answer(45_500)
    h.tick()
    assert [e["n"] for e in h.events("continue")] == [1, 2, 3, 1]
    assert h.events("stalled") == []


def test_stall_clears_on_new_commit(h):
    h.start()
    h.turn(45_000)
    nudge_until_stalled(h)
    h.tick()
    assert h.s["relay"]["stalled"] is True
    h.heads["obs/a"] = "c9"  # e.g. the user committed a fix by hand
    h.advance(NUDGE_GAP)
    h.tick()
    assert h.s["relay"]["stalled"] is False and len(h.events("unstalled")) == 1
    assert h.events("continue")[-1]["n"] == 1


def test_user_prompt_clears_stall_but_pauses(h):
    h.start()
    h.turn(45_000)
    nudge_until_stalled(h)
    h.tick()
    assert h.s["relay"]["stalled"] is True
    h.advance(5)
    h.user_turn(46_000)
    h.advance(NUDGE_GAP)
    h.tick()
    r = h.s["relay"]
    assert r["stalled"] is False and r["paused"] is True
    assert h.events("continue")[-1]["n"] == NUDGE_MAX  # nothing new sent


def test_user_prompt_pauses_continue_until_next_commit(h):
    h.start()
    h.turn(42_000)
    h.tick()
    assert len(h.events("continue")) == 1
    h.advance(NUDGE_GAP)
    h.user_turn(44_000, text="why did you pick a list for tags?")
    h.tick()
    (ev,) = h.events("continue_paused")
    assert ev["reason"] == "user prompt"
    sent = len(h.sent)
    for _ in range(5):  # the user keeps the agent idle: no continue prompts
        h.advance(NUDGE_GAP * 2)
        h.tick()
    assert len(h.sent) == sent and len(h.events("continue")) == 1
    assert h.events("stalled") == []
    # A second user prompt keeps it paused and is logged once.
    h.user_turn(45_000, text="ok, go on")
    h.tick()
    assert len(h.events("continue_paused")) == 2 and len(h.sent) == sent
    # The agent commits during a later turn: continue prompts resume, counted afresh.
    h.heads["obs/a"] = "c2"
    h.user_turn(46_000, text="commit that")
    h.tick()  # pause recorded with the new head, so still paused
    assert len(h.sent) == sent
    h.heads["obs/a"] = "c3"
    h.turn(47_000, prompt=f"[obs-relay {h.s['relay']['nudge_id']}] Continue")
    h.advance(NUDGE_GAP)
    h.tick()
    assert h.events("continue_resumed")[0]["reason"] == "new commit"
    assert h.events("continue")[-1]["n"] == 1 and len(h.sent) == sent + 1


def test_tagged_prompts_do_not_pause(h):
    h.start()
    h.turn(42_000)  # the tagged start prompt
    h.tick()
    rid = h.s["relay"]["nudge_id"]
    h.advance(NUDGE_GAP)
    h.answer(43_000)  # the agent answers the tagged continue prompt
    h.tick()
    assert h.events("continue_paused") == []
    assert [e["n"] for e in h.events("continue")] == [1, 2] and rid


def test_continue_send_failure_stalls(h):
    h.start()
    h.turn(45_000)
    h.fail_send = True
    h.tick()
    assert h.s["relay"]["stalled"] is True
    assert h.events("stalled")[0]["reason"].startswith("could not type into pane %1")


def test_continue_despite_early_passing(h):
    """The M6 attempt-1 case: passing after step 1 of 2 must not stop continue prompts."""
    h.start()
    h.status.write_text(
        "Current step: 1 of 2 done\nNext step: 2 - document the CLI in README.md\n"
        "Last step: no\nDone-when check: passing\n"
    )
    h.turn(45_000)
    h.tick()
    assert len(h.events("continue")) == 1
