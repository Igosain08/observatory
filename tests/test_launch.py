import json
import shlex

import pytest
from typer.testing import CliRunner

from observatory import cli, launch, paths, state, tmux
from observatory import plan as pm
from tests.conftest import git
from tests.test_plan import make_plan, task

runner = CliRunner()

PLAN = make_plan(
    task("store", ["notes/models.py", "notes/store.py", "tests/test_store.py"]),
    task(
        "api",
        ["notes/api.py", "tests/test_api_tags.py"],
        reads=["notes/store.py"],
        depends_on=["store"],
    ),
)
PLAN["warnings"] = ["store owns NoteStore.search(query, tag)"]


class FakeTmux:
    """Records tmux calls; hands out pane ids %0, %1, ..."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.sessions: set[str] = set()
        self.next = 0

    def __call__(self, args):
        self.calls.append(args)
        if args[0] == "has-session":
            if args[2].lstrip("=") not in self.sessions:
                raise tmux.TmuxError("no session")
            return ""
        if args[0] == "new-session":
            self.sessions.add(args[args.index("-s") + 1])
        if args[0] == "kill-session":
            self.sessions.discard(args[2].lstrip("="))
        if "-P" in args:
            pane = f"%{self.next}"
            self.next += 1
            return pane + "\n"
        return ""

    def typed(self) -> dict[str, str]:
        """pane -> the text typed into it with send-keys -l."""
        return {c[2]: c[4] for c in self.calls if c[0] == "send-keys" and c[3] == "-l"}


@pytest.fixture(autouse=True)
def no_global_git_config(monkeypatch, tmp_path):
    """Keep the user's global gitignore (which may ignore settings.local.json) out."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    # Never touch the real ~/.claude.json: pre_trust writes here instead.
    (tmp_path / "claude-config").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-config"))


@pytest.fixture
def fake_tmux(monkeypatch):
    fake = FakeTmux()
    monkeypatch.setattr(tmux, "run", fake)
    monkeypatch.setattr(launch.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")
    return fake


def write_plan(root, plan=PLAN):
    pm.dump_plan(plan, root / ".obs" / "plan.yaml")


def do_launch(root, **kw):
    limits = launch.parse_limits({})
    return launch.launch(root, limits, say=lambda m: None, **kw)


# Limits


def test_parse_tokens():
    assert launch.parse_tokens("150k") == 150_000
    assert launch.parse_tokens("15K") == 15_000
    assert launch.parse_tokens("42") == 42
    assert launch.parse_tokens(7) == 7
    for bad in ("", "k", "1.5k", "-3", "10m"):
        with pytest.raises(ValueError):
            launch.parse_tokens(bad)


def test_parse_limits_defaults_and_args():
    limits = launch.parse_limits({})
    assert limits == {
        "min_growth": 60_000,
        "soft": 150_000,
        "hard": 220_000,
        "repeat_reads": 3,
        "repeat_fails": 3,
    }
    small = launch.parse_limits({"soft": "50k", "hard": "60k", "min_growth": "15k"})
    assert launch.limits_args(small) == [
        "--min-growth", "15k", "--soft", "50k", "--hard", "60k",
        "--repeat-reads", "3", "--repeat-fails", "3",
    ]  # fmt: skip
    with pytest.raises(ValueError, match="larger than --hard"):
        launch.parse_limits({"soft": "70k", "hard": "60k"})


# obs launch


def test_launch_creates_worktrees_and_files(repo, fake_tmux):
    write_plan(repo)
    record = do_launch(repo)
    home = (repo / ".obs").resolve()

    for t in PLAN["tasks"]:
        wt = paths.worktree_path(repo, t["name"])
        assert wt.is_dir()
        assert git(wt, "branch", "--show-current").strip() == t["branch"]
        assert git(wt, "status", "--porcelain") == ""  # all agent files are excluded

        brief = (wt / ".work" / "BRIEF.md").read_text()
        assert f'# Brief for agent "{t["name"]}"' in brief
        assert t["goal"] in brief and "Done when" in brief
        assert "store owns NoteStore.search(query, tag)" in brief
        status = (wt / ".work" / "STATUS.md").read_text()
        assert "Current step: start" in status
        assert "Next step: read the brief and plan the first step" in status
        assert "Last step: no" in status
        assert json.loads((wt / ".work" / "obs.json").read_text()) == {
            "agent": t["name"],
            "home": str(home),
        }
        local = (wt / "CLAUDE.local.md").read_text()
        assert local.startswith(f'# You are agent "{t["name"]}" in an Observatory session')
        assert "@.work/BRIEF.md\n@.work/STATUS.md" in local
        assert "Do not ask for confirmation: Observatory will tell you to" in local
        assert "Only when every step is finished and the done-when check passes" in local
        assert '"Done-when check: passing" and "Current step: done" in STATUS.md' in local
        assert 'write the blocker under "Open questions" in STATUS.md,\n  commit, and stop' in local
        assert "Done-when check: not passing yet" in status
        settings = json.loads((wt / ".claude" / "settings.local.json").read_text())
        assert settings["statusLine"]["command"] == "obs-probe statusline"
        assert set(settings["hooks"]) == set(launch.HOOKS)

    api_brief = (paths.worktree_path(repo, "api") / ".work" / "BRIEF.md").read_text()
    assert '"store" (branch obs/store) owns: notes/models.py' in api_brief
    assert "## Depends on\n- store" in api_brief
    assert '"api"' not in api_brief.split("## Other agents")[1]

    exclude = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    for pat in ["/.obs/", "/.work/", "/CLAUDE.local.md", "/.claude/settings.local.json"]:
        assert pat in exclude
    assert git(repo, "status", "--porcelain") == ""

    assert record == {"session": "obs-repo", "agents": {"store": "%0", "api": "%1"}, "watch": "%2"}
    assert json.loads((repo / ".obs" / "panes.json").read_text()) == record
    events = state.read_events(str(home))
    assert [(e["agent"], e["event"], e["pane"]) for e in events] == [
        ("store", "launched", "%0"),
        ("api", "launched", "%1"),
    ]
    assert state.read_state(str(home), "api")["state"] is None


def test_launch_tmux_layout_and_commands(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo, size=(160, 48))
    calls = fake_tmux.calls
    new = next(c for c in calls if c[0] == "new-session")
    assert new[new.index("-s") + 1] == "obs-repo"
    assert new[new.index("-x") + 1] == "160" and new[new.index("-y") + 1] == "48"
    assert new[new.index("-c") + 1] == str(paths.worktree_path(repo, "store"))
    splits = [c for c in calls if c[0] == "split-window"]
    assert len(splits) == 2
    watch_split = splits[-1]
    assert "-f" in watch_split and watch_split[watch_split.index("-l") + 1] == "10"
    # Agent panes are tiled before the full-width watch pane is added.
    assert calls.index(["select-layout", "-t", "%0", "tiled"]) < calls.index(watch_split)

    typed = fake_tmux.typed()
    store = shlex.split(typed["%0"])
    wt = str(paths.worktree_path(repo, "store"))
    home = str((repo / ".obs").resolve())
    assert store == [
        "cd", wt, "&&", "OBS_AGENT=store", f"OBS_HOME={home}",
        "claude", "--strict-mcp-config", launch.START_PROMPT,
    ]  # fmt: skip
    assert shlex.split(typed["%2"]) == [
        "cd", str(repo), "&&", "obs", "watch",
        "--min-growth", "60k", "--soft", "150k", "--hard", "220k",
        "--repeat-reads", "3", "--repeat-fails", "3",
    ]  # fmt: skip
    enters = [c for c in calls if c[0] == "send-keys" and c[-1] == "Enter"]
    assert len(enters) == 3


def test_launch_model(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo, model="sonnet")
    for pane in ("%0", "%1"):
        args = shlex.split(fake_tmux.typed()[pane])
        assert args[args.index("claude") :][:4] == [
            "claude", "--strict-mcp-config", "--model", "sonnet",
        ]  # fmt: skip
    assert "--model" not in fake_tmux.typed()["%2"]  # not the watch pane


def test_cli_launch_model(monkeypatch, repo, fake_tmux):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["launch", "--model", "sonnet"])
    assert result.exit_code == 0, result.output
    assert "--model sonnet" in fake_tmux.typed()["%0"]


def test_cli_launch_autocompact(monkeypatch, repo, fake_tmux):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["launch", "--autocompact", "200k"])
    assert result.exit_code == 0, result.output
    for pane in ("%0", "%1"):
        assert "--autocompact 200k" in fake_tmux.typed()[pane]
    assert "--autocompact" not in fake_tmux.typed()["%2"]  # not the watch pane
    events = [json.loads(x) for x in (repo / ".obs" / "events.jsonl").read_text().splitlines()]
    assert {e.get("autocompact") for e in events if e["event"] == "launched"} == {"200k"}


def test_launch_refuses_bad_autocompact(repo, fake_tmux):
    write_plan(repo)
    with pytest.raises(launch.LaunchError, match="autocompact"):
        do_launch(repo, autocompact="200k; rm -rf /")


def test_launch_keep_mcp(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo, keep_mcp=True)
    assert "--strict-mcp-config" not in fake_tmux.typed()["%0"]


def test_launch_refuses_plan_errors(repo, fake_tmux):
    bad = make_plan(task("a", ["notes/store.py"]), task("b", ["notes/store.py"]))
    write_plan(repo, bad)
    with pytest.raises(launch.LaunchError, match="owned by more than one task"):
        do_launch(repo)
    assert fake_tmux.calls == []
    assert not paths.worktree_path(repo, "a").exists()


def test_launch_refuses_missing_plan(repo, fake_tmux):
    with pytest.raises(launch.LaunchError, match="run `obs plan` first"):
        do_launch(repo)


def test_launch_refuses_running_session(repo, fake_tmux):
    write_plan(repo)
    fake_tmux.sessions.add("obs-repo")
    with pytest.raises(launch.LaunchError, match="already running"):
        do_launch(repo)
    assert not paths.worktree_path(repo, "store").exists()


def test_launch_reuses_existing_branch(repo, fake_tmux):
    git(repo, "branch", "obs/store")
    git(repo, "commit", "-q", "--allow-empty", "-m", "later")
    write_plan(repo)
    notes = []
    launch.launch(repo, launch.parse_limits({}), say=notes.append)
    assert "store: branch obs/store already exists, reusing it" in notes
    wt = paths.worktree_path(repo, "store")
    # The existing branch is checked out as is, not reset to base.
    assert git(wt, "log", "-1", "--format=%s").strip() == "Notes app"


def test_relaunch_reuses_worktree_and_keeps_status(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo)
    status = paths.worktree_path(repo, "store") / ".work" / "STATUS.md"
    status.write_text("Current step: 3\n")
    launch.stop(repo)
    notes = []
    launch.launch(repo, launch.parse_limits({}), say=notes.append)
    assert status.read_text() == "Current step: 3\n"
    assert any("reusing worktree" in n for n in notes)
    assert "store: kept existing .work/STATUS.md" in notes


def test_launch_refuses_foreign_directory(repo, fake_tmux):
    write_plan(repo)
    paths.worktree_path(repo, "api").mkdir()
    with pytest.raises(launch.LaunchError, match="not a worktree"):
        do_launch(repo)


def test_merge_settings_keeps_existing(tmp_path):
    path = tmp_path / ".claude" / "settings.local.json"
    path.parent.mkdir()
    existing = {
        "permissions": {"allow": ["Bash(ls)"]},
        "statusLine": {"type": "command", "command": "my-line"},
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]},
    }
    path.write_text(json.dumps(existing))
    notes = launch.merge_settings(path)
    assert notes == [f"{path}: replaced status line 'my-line'"]
    data = json.loads(path.read_text())
    assert data["permissions"] == {"allow": ["Bash(ls)"]}
    assert data["statusLine"] == launch.STATUS_LINE
    stop_cmds = [h["command"] for g in data["hooks"]["Stop"] for h in g["hooks"]]
    assert stop_cmds == ["say done", "obs-probe hook stop"]
    # Merging again adds nothing.
    assert launch.merge_settings(path) == []
    assert json.loads(path.read_text()) == data


def test_merge_settings_bad_json(tmp_path):
    path = tmp_path / "settings.local.json"
    path.write_text("{nope")
    with pytest.raises(launch.LaunchError, match="not valid JSON"):
        launch.merge_settings(path)


def test_settings_exclude_skipped_when_already_ignored(repo, fake_tmux):
    (repo / ".gitignore").write_text(".claude/settings.local.json\n")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-q", "-m", "ignore")
    write_plan(repo)
    do_launch(repo)
    exclude = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    assert "/.claude/settings.local.json" not in exclude


# Workspace trust


def test_pre_trust_creates_entry(repo, tmp_path):
    config = tmp_path / "claude-config" / ".claude.json"
    assert launch.claude_config_path() == config
    key = str(repo.resolve())
    change = launch.pre_trust(repo)
    assert change == (
        f'changed {config}: projects["{key}"].hasTrustDialogAccepted absent -> true '
        "(new file, no backup)"
    )
    data = json.loads(config.read_text())
    assert data == {"projects": {key: {"hasTrustDialogAccepted": True}}}
    assert config.stat().st_mode & 0o777 == 0o600
    assert launch.pre_trust(repo) is None  # already trusted: file left alone
    assert not config.with_name(".claude.json.obs-backup").exists()


def test_pre_trust_backs_up_and_keeps_other_settings(repo, tmp_path):
    config = tmp_path / "claude-config" / ".claude.json"
    backup = config.with_name(".claude.json.obs-backup")
    key = str(repo.resolve())
    other = {"numStartups": 7, "projects": {"/x": {"allowedTools": ["Read"]}}}
    other["projects"][key] = {"hasTrustDialogAccepted": False, "mcpServers": {}}
    original = json.dumps(other)
    config.write_text(original)
    config.chmod(0o640)
    change = launch.pre_trust(repo)
    assert change == (
        f'changed {config}: projects["{key}"].hasTrustDialogAccepted false -> true '
        f"(backup in {backup})"
    )
    assert backup.read_text() == original
    assert backup.stat().st_mode & 0o777 == 0o640
    data = json.loads(config.read_text())
    assert data["numStartups"] == 7 and data["projects"]["/x"] == {"allowedTools": ["Read"]}
    assert data["projects"][key] == {"hasTrustDialogAccepted": True, "mcpServers": {}}
    assert config.stat().st_mode & 0o777 == 0o640
    assert sorted(config.parent.iterdir()) == [config, backup]  # no temp file left


def test_pre_trust_bad_json(repo, tmp_path):
    config = tmp_path / "claude-config" / ".claude.json"
    config.write_text("{nope")
    with pytest.raises(launch.LaunchError, match="not valid JSON"):
        launch.pre_trust(repo)
    assert config.read_text() == "{nope"


def test_launch_pre_trusts_repo(repo, fake_tmux, tmp_path):
    config = tmp_path / "claude-config" / ".claude.json"
    config.write_text("{}")
    write_plan(repo)
    notes = []
    launch.launch(repo, launch.parse_limits({}), say=notes.append)
    assert any(n.startswith(f"changed {config}:") and "backup in" in n for n in notes)
    data = json.loads(config.read_text())
    assert data["projects"][str(repo.resolve())]["hasTrustDialogAccepted"] is True


def test_excludes_are_anchored(repo, fake_tmux):
    # A tracked nested CLAUDE.local.md, .work/ and .obs/ in the target repo stay visible.
    for rel in ["docs/CLAUDE.local.md", "notes/.work/keep.txt", "notes/.obs/keep.txt"]:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("mine\n")
    write_plan(repo)
    do_launch(repo)
    exclude = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    added = [line for line in exclude if line and not line.startswith("#")]
    assert added == ["/.obs/", "/.work/", "/CLAUDE.local.md", "/.claude/settings.local.json"]
    status = git(repo, "status", "--porcelain", "--untracked-files=all")
    for rel in ["docs/CLAUDE.local.md", "notes/.work/keep.txt", "notes/.obs/keep.txt"]:
        assert f"?? {rel}" in status
    # The root-level files obs writes are still hidden in every worktree.
    wt = paths.worktree_path(repo, "store")
    assert (wt / "CLAUDE.local.md").exists() and (wt / ".work" / "BRIEF.md").exists()
    assert git(wt, "status", "--porcelain", "--untracked-files=all") == ""


# obs stop


def test_stop(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo)
    assert launch.stop(repo) is True
    assert "obs-repo" not in fake_tmux.sessions
    assert not (repo / ".obs" / "panes.json").exists()
    assert paths.worktree_path(repo, "store").is_dir()  # worktrees stay
    assert launch.stop(repo) is False


def test_cli_stop_without_session(monkeypatch, repo, fake_tmux):
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["stop"])
    assert result.exit_code == 0
    assert "No tmux session obs-repo running." in result.output


# obs clean


def launched(repo):
    write_plan(repo)
    do_launch(repo)
    launch.stop(repo)


def test_clean_removes_worktrees_keeps_branches(repo, fake_tmux):
    launched(repo)
    removed = launch.clean(repo)
    assert {p.name for p in removed} == {"repo-obs-store", "repo-obs-api"}
    assert not paths.worktree_path(repo, "store").exists()
    assert len(paths.list_worktrees(repo)) == 1
    assert paths.branch_exists(repo, "obs/store") and paths.branch_exists(repo, "obs/api")


def test_clean_refuses_uncommitted(repo, fake_tmux):
    launched(repo)
    wt = paths.worktree_path(repo, "api")
    (wt / "notes" / "api.py").write_text("changed\n")
    (wt / "notes" / "new.py").write_text("new\n")
    with pytest.raises(launch.LaunchError) as e:
        launch.clean(repo)
    msg = str(e.value)
    assert "obs clean --force" in msg and "M notes/api.py" in msg and "?? notes/new.py" in msg
    assert wt.exists() and paths.worktree_path(repo, "store").exists()  # nothing removed

    removed = launch.clean(repo, force=True)
    assert len(removed) == 2 and not wt.exists()
    assert paths.branch_exists(repo, "obs/api")


def test_clean_refuses_running_session(repo, fake_tmux):
    write_plan(repo)
    do_launch(repo)
    with pytest.raises(launch.LaunchError, match="obs stop"):
        launch.clean(repo, force=True)


def test_clean_ignores_other_worktrees(repo, fake_tmux):
    other = repo.parent / "elsewhere"
    git(repo, "worktree", "add", "-q", str(other), "-b", "side")
    launched(repo)
    launch.clean(repo)
    assert other.exists()


def test_cli_clean(monkeypatch, repo, fake_tmux):
    launched(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["clean"])
    assert result.exit_code == 0, result.output
    assert "Removed" in result.output and "repo-obs-store" in result.output
    result = runner.invoke(cli.app, ["clean"])
    assert "No agent worktrees to remove." in result.output


def test_cli_launch_not_a_tty(monkeypatch, repo, fake_tmux):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["launch", "--soft", "50k", "--hard", "60k"])
    assert result.exit_code == 0, result.output
    assert "Attach with: tmux attach -t obs-repo" in result.output
    assert "--soft 50k --hard 60k" in fake_tmux.typed()["%2"]


def test_cli_launch_bad_limit(monkeypatch, repo, fake_tmux):
    write_plan(repo)
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["launch", "--soft", "lots"])
    assert result.exit_code == 1
    assert "not a whole number" in result.output
    assert fake_tmux.calls == []


def test_templates_are_not_ignored_by_git():
    """A template hidden by an exclude pattern would never be committed (M3 bug)."""
    from importlib import resources
    from pathlib import Path

    folder = Path(str(resources.files("observatory").joinpath("templates")))
    names = sorted(p.name for p in folder.iterdir() if p.is_file())
    assert names == ["BRIEF.md", "STATUS.md", "claude-local.md"]
    for name in names:
        out = paths.git(["check-ignore", "-q", str(folder / name)], folder, check=False)
        assert out.returncode == 1, f"{name} is ignored by git"
