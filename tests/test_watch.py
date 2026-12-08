import json
import os

from rich.console import Console
from typer.testing import CliRunner

from observatory import cli, launch, paths, probe, state, watch
from observatory.relay import iso
from tests.conftest import git
from tests.test_launch import PLAN, write_plan

runner = CliRunner()
LIMITS = {
    "min_growth": 15_000, "soft": 50_000, "hard": 60_000, "repeat_reads": 3, "repeat_fails": 3
}
NOW = 1_800_000_000.0


def agent(**kw):
    s = state.blank_state("a")
    s.update({"state": "busy", "hook_at": iso(NOW - 5)})
    relay = kw.pop("relay", {})
    s.update(kw)
    s["relay"].update(relay)
    return s


def text(renderable, width=140) -> str:
    console = Console(record=True, width=width, color_system=None)
    console.print(renderable)
    return console.export_text()


# State column


def test_display_state():
    assert watch.display_state(agent(), NOW) == "busy"
    assert watch.display_state(agent(state="idle"), NOW) == "idle"
    assert watch.display_state(agent(state=None), NOW) == "-"
    stale = iso(NOW - watch.STALE_AFTER)
    assert watch.display_state(agent(hook_at=stale), NOW) == "needs you?"
    assert watch.display_state(agent(state="waiting", hook_at=stale), NOW) == "needs you?"
    assert watch.display_state(agent(state="idle", hook_at=stale), NOW) == "idle"
    for phase in ("handoff", "clear", "resume"):
        assert watch.display_state(agent(relay={"phase": phase}), NOW) == "relaying"
    assert watch.display_state(agent(relay={"phase": "failed"}), NOW) == "needs you"
    assert watch.display_state(agent(state="idle", relay={"stalled": True}), NOW) == "needs you"


def test_ctx_colours():
    def ctx(tokens, pct=None):
        t = watch.ctx_text(agent(ctx_tokens=tokens, ctx_pct=pct), LIMITS)
        return t.plain, t.style

    assert ctx(84_210, 9) == ("84k 9%", "red")
    assert ctx(49_999, 5) == ("50k 5%", "green")
    assert ctx(50_000, 5) == ("50k 5%", "yellow")
    assert ctx(59_000) == ("59k", "yellow")
    assert ctx(60_000) == ("60k", "red")
    assert ctx(None) == ("?", "dim")


def test_last_handoff():
    assert watch.last_handoff(agent()).plain == "-"
    ok = watch.last_handoff(agent(relay={"last": iso(NOW), "last_ok": True}))
    assert ok.plain.endswith(" ok") and ok.style == "green"
    bad = watch.last_handoff(agent(relay={"last": iso(NOW), "last_ok": False}))
    assert bad.plain.endswith(" failed") and bad.style == "red"


def test_render_table_and_events():
    rows = [
        watch.Row(1, "store", "obs/store", agent(ctx_tokens=52_000, ctx_pct=5,
                  relay={"phase": "handoff", "count": 1}), 2),
        watch.Row(2, "api", "obs/api", agent(state="idle", ctx_tokens=41_000), None),
    ]  # fmt: skip
    events = [
        {"ts": iso(NOW), "agent": "store", "event": "relay_start", "id": "3f9a",
         "reason": "soft+commit", "tokens_before": 52_000},
    ]  # fmt: skip
    out = text(watch.render(rows, events, LIMITS, NOW, "relay on · q quit"))
    lines = out.splitlines()
    header = next(line for line in lines if "Agent" in line)
    for col in ("#", "Agent", "Branch", "State", "Ctx", "Relays", "Last handoff", "Commits"):
        assert col in header
    store = next(line for line in lines if "store" in line and "obs/store" in line)
    assert "relaying" in store and "52k 5%" in store and store.rstrip().endswith("2")
    api = next(line for line in lines if "obs/api" in line)
    assert "idle" in api and "41k" in api and api.rstrip().endswith("?")
    assert any("store relay_start id=3f9a reason=soft+commit tokens_before=52000" in ln
               for ln in lines)  # fmt: skip
    assert lines[-1].startswith("relay on · q quit") or "relay on · q quit" in out
    assert len([ln for ln in lines if ln.strip()]) <= 10  # fits the 10-line watch pane


# Files


def test_write_limits_is_read_by_probe(tmp_path):
    home = tmp_path / ".obs"
    watch.write_limits(home, LIMITS, os.getpid())
    data = probe.read_limits(str(home))
    assert data["soft"] == 50_000 and data["hard"] == 60_000 and data["pid"] == os.getpid()
    assert watch.watch_running(home)
    watch.write_limits(home, LIMITS, None)
    assert "pid" not in json.loads((home / "limits.json").read_text())
    assert not watch.watch_running(home)


def test_watch_running_dead_pid(tmp_path):
    home = tmp_path / ".obs"
    assert not watch.watch_running(home)  # no file
    watch.write_limits(home, LIMITS, 2**22 + 12345)  # above macOS and Linux pid ranges
    assert not watch.watch_running(home)


def test_load_agents_and_commit_count(repo):
    write_plan(repo)
    (repo / ".obs" / "panes.json").write_text(
        json.dumps({"session": "obs-repo", "agents": {"store": "%3"}, "watch": "%5"})
    )
    plan, agents = watch.load_agents(repo)
    assert list(agents) == ["store", "api"]
    assert agents["store"].pane == "%3" and agents["api"].pane is None
    assert agents["api"].worktree == paths.worktree_path(repo, "api")
    git(repo, "branch", "obs/store")
    assert watch.commit_count(repo, "main", "obs/store") == 0
    git(repo, "checkout", "-q", "obs/store")
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    git(repo, "checkout", "-q", "main")
    assert watch.commit_count(repo, "main", "obs/store") == 1
    assert watch.commit_count(repo, "main", "obs/api") is None  # no branch yet
    assert watch.branch_head(repo, "obs/api") is None
    assert len(watch.branch_head(repo, "obs/store")) == 40


# The loop's pieces


def make_watch(repo, monkeypatch, sent):
    write_plan(repo)
    (repo / ".obs" / "panes.json").write_text(
        json.dumps({"session": "obs-repo", "agents": {"store": "%0", "api": "%1"}})
    )
    monkeypatch.setattr(watch, "send_to_pane", lambda pane, t: sent.append((pane, t)))
    return watch.Watch(repo, LIMITS)


def test_keys_force_a_relay(repo, monkeypatch):
    w = make_watch(repo, monkeypatch, [])
    assert w.key("r") is True and w.pending_r
    assert "relay which agent? 1-2" in text(w.view(NOW))
    assert w.key("2") is True and not w.pending_r
    assert w.message == "api: relay requested"
    assert state.read_state(str(w.home), "api")["relay"]["force"] is True
    w.key("r")
    w.key("x")  # cancels
    assert not state.read_state(str(w.home), "store")["relay"].get("force")
    assert w.key("q") is False


def test_step_runs_relay_and_counts_commits(repo, monkeypatch):
    sent = []
    w = make_watch(repo, monkeypatch, sent)
    home = str(w.home)
    at = iso(NOW - 10)

    def ready(s):
        s.update(state="idle", state_at=at, ctx_tokens=65_000, tokens_base=40_000)

    state.update_state(home, "store", ready)
    w.relay.clock = lambda: NOW
    w.step(NOW)
    assert state.read_state(home, "store")["relay"]["phase"] == "handoff"
    assert sent and sent[0][0] == "%0" and sent[0][1].startswith("[obs-relay ")
    assert w.commits == {"store": None, "api": None}
    out = text(w.view(NOW))
    assert "relaying" in out and "relay_start" in out


def test_step_with_relay_off(repo, monkeypatch):
    sent = []
    w = make_watch(repo, monkeypatch, sent)
    w.relay_on = False
    state.update_state(
        str(w.home), "store",
        lambda s: s.update(state="idle", state_at=iso(NOW - 10), ctx_tokens=65_000,
                           tokens_base=40_000),
    )  # fmt: skip
    w.relay.clock = lambda: NOW
    w.step(NOW)
    assert sent == []
    assert "relay off" in text(w.view(NOW))


def test_step_with_continue_off(repo, monkeypatch):
    sent = []
    w = make_watch(repo, monkeypatch, sent)
    w.continue_on = False
    state.update_state(
        str(w.home), "store",
        lambda s: s.update(state="idle", state_at=iso(NOW - 10), ctx_tokens=45_000,
                           tokens_base=40_000, last_prompt_at=iso(NOW - 20),
                           last_prompt_tag="start"),
    )  # fmt: skip
    w.relay.clock = lambda: NOW
    w.step(NOW)
    assert sent == []
    assert "relay on · continue off" in text(w.view(NOW))
    w.continue_on = True
    w.step(NOW)
    assert sent and sent[-1][1].startswith("[obs-relay ")


def test_launch_passes_switches_to_watch(tmp_path):
    cmd = launch.watch_command(tmp_path, LIMITS, ["--no-relay"])
    assert cmd.endswith("--repeat-fails 3 --no-relay")
    assert "--no-relay" not in launch.watch_command(tmp_path, LIMITS)


# obs relay


def test_cli_relay(monkeypatch, repo):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["relay", "store"])
    assert result.exit_code == 0, result.output
    assert "store: relay requested" in result.output
    assert "obs watch is not running" in result.output
    assert state.read_state(str(repo / ".obs"), "store")["relay"]["force"] is True

    watch.write_limits(repo / ".obs", LIMITS, os.getpid())
    result = runner.invoke(cli.app, ["relay", "api"])
    assert result.exit_code == 0 and "not running" not in result.output


def test_cli_relay_unknown_agent(monkeypatch, repo):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["relay", "nobody"])
    assert result.exit_code == 1
    assert "no agent 'nobody' in plan.yaml (store, api)" in result.output


def test_cli_relay_while_relaying(monkeypatch, repo):
    write_plan(repo)
    monkeypatch.chdir(repo)
    state.update_state(str(repo / ".obs"), "store", lambda s: s["relay"].update(phase="clear"))
    result = runner.invoke(cli.app, ["relay", "store"])
    assert result.exit_code == 1 and "already relaying (phase clear)" in result.output


def test_launch_passes_small_limits_to_watch():
    small = launch.parse_limits({"soft": "50k", "hard": "60k", "min_growth": "15k"})
    assert small == LIMITS
    assert PLAN["tasks"][0]["name"] == "store"
