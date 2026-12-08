import json

from typer.testing import CliRunner

from observatory import cli
from observatory import plan as pm
from tests.conftest import git
from tests.test_plan import GOOD, make_plan, reply, task

runner = CliRunner()


def use_planner(monkeypatch, *replies):
    calls = []

    def fake(prompt, root):
        calls.append(prompt)
        return replies[min(len(calls), len(replies)) - 1]

    monkeypatch.setattr(cli, "PLANNER", fake)
    return calls


def test_obs_plan_writes_valid_plan(monkeypatch, repo):
    monkeypatch.chdir(repo / "notes")
    calls = use_planner(monkeypatch, reply(GOOD))
    result = runner.invoke(cli.app, ["plan", "add tags and search to notes"])
    assert result.exit_code == 0, result.output
    assert len(calls) == 1 and "at most 3 tasks" in calls[0]
    written = pm.load_plan(repo / ".obs" / "plan.yaml")
    assert written == GOOD
    assert "Wrote .obs/plan.yaml. Edit it if needed, then run `obs launch`." in result.output
    assert "storage" in result.output and "error" not in result.output
    assert git(repo, "status", "--porcelain") == ""  # .obs/ is excluded


def test_obs_plan_options(monkeypatch, repo):
    git(repo, "branch", "develop")
    monkeypatch.chdir(repo)
    calls = use_planner(monkeypatch, reply(make_plan(task("a", ["x.py"]))))
    result = runner.invoke(
        cli.app, ["plan", "g", "--agents", "2", "--base", "develop", "--test", "make test"]
    )
    assert result.exit_code == 0, result.output
    assert "at most 2 tasks" in calls[0] and "Test command: make test" in calls[0]
    written = pm.load_plan(repo / ".obs" / "plan.yaml")
    assert written["base"] == "develop" and written["test_command"] == "make test"


def test_obs_plan_with_errors_still_writes_and_exits_1(monkeypatch, repo):
    monkeypatch.chdir(repo)
    bad = make_plan(task("a", ["notes/api.py"]), task("b", ["notes/api.py"]))
    use_planner(monkeypatch, reply(bad))
    result = runner.invoke(cli.app, ["plan", "g"])
    assert result.exit_code == 1
    assert "notes/api.py is owned by more than one task: a, b" in result.output
    assert "with 1 error(s)" in result.output
    assert (repo / ".obs" / "plan.yaml").exists()


def test_obs_plan_keeps_a_backup(monkeypatch, repo):
    monkeypatch.chdir(repo)
    (repo / ".obs").mkdir()
    (repo / ".obs" / "plan.yaml").write_text("my edited plan\n")
    use_planner(monkeypatch, reply(GOOD))
    assert runner.invoke(cli.app, ["plan", "g"]).exit_code == 0
    assert (repo / ".obs" / "plan.yaml.bak").read_text() == "my edited plan\n"


def test_obs_plan_planner_failure(monkeypatch, repo):
    monkeypatch.chdir(repo)
    use_planner(monkeypatch, "no json", "no json")
    result = runner.invoke(cli.app, ["plan", "g"])
    assert result.exit_code == 1
    assert "after a retry" in result.output
    assert not (repo / ".obs" / "plan.yaml").exists()


def test_obs_plan_outside_repo(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(cli.app, ["plan", "g"])
    # Rich may wrap the message when the temp path is long (as on Linux CI).
    assert result.exit_code == 1 and "not inside a git repo" in " ".join(result.output.split())


def test_obs_plan_detached_head(monkeypatch, repo):
    git(repo, "checkout", "-q", "--detach")
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["plan", "g"])
    assert result.exit_code == 1 and "--base" in result.output


def test_reply_helper_shape():
    assert "goal" not in json.loads(reply(GOOD))


def test_obs_plan_model(monkeypatch, repo):
    monkeypatch.chdir(repo)
    seen = []

    def fake(prompt, root, model=None):
        seen.append(model)
        return reply(GOOD)

    monkeypatch.setattr(cli, "PLANNER", fake)
    result = runner.invoke(cli.app, ["plan", "goal", "--model", "opus"])
    assert result.exit_code == 0, result.output
    assert seen == ["opus"]


def test_claude_planner_passes_model(monkeypatch, tmp_path):
    import subprocess

    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        out = json.dumps({"result": "{}", "is_error": False})
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(pm.subprocess, "run", fake_run)
    pm.claude_planner("p", tmp_path, model="opus")
    pm.claude_planner("p", tmp_path)
    assert calls[0][-2:] == ["--model", "opus"]
    assert "--model" not in calls[1]
