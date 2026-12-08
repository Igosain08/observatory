import tempfile

import pytest
from typer.testing import CliRunner

from observatory import cli, launch, merge, paths
from observatory import plan as pm
from tests.conftest import git
from tests.test_plan import make_plan, task

runner = CliRunner()


@pytest.fixture(autouse=True)
def scratch_in_tmp(monkeypatch, tmp_path):
    """Scratch worktrees go under tmp_path, so kept ones are cleaned up with it."""
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))


def branch(repo, name, files, base="main", message=None):
    """Create branch `name` from `base` with one commit writing `files`."""
    git(repo, "checkout", "-q", "-b", name, base)
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message or f"work on {name}")
    git(repo, "checkout", "-q", "main")


def write_plan(repo, *tasks, test_command="true"):
    plan = make_plan(*tasks)
    plan["test_command"] = test_command
    pm.dump_plan(plan, repo / ".obs" / "plan.yaml")
    return plan


def refs(repo):
    return git(repo, "for-each-ref", "--format=%(refname) %(objectname)")


def worktrees(repo):
    return [w["worktree"] for w in paths.list_worktrees(repo)]


# Order and ownership


def test_merge_order_follows_dependencies():
    tasks = [
        task("api", [], depends_on=["store"]),
        task("docs", [], depends_on=["api"]),
        task("store", []),
        task("export", []),
    ]
    assert [t["name"] for t in merge.merge_order(tasks)] == ["store", "api", "docs", "export"]


def test_outside_owns():
    changed = ["notes/store.py", "notes/tags/a.py", "README.md", "tests/test_store.py"]
    owns = ["notes/store.py", "notes/tags/**", "tests/test_*.py"]
    assert merge.outside_owns(owns, changed) == ["README.md"]
    assert merge.outside_owns(["notes/"], ["notes/x.py", "docs/a.md"]) == ["docs/a.md"]
    assert merge.outside_owns([], ["a.py"]) == ["a.py"]


# merge.run


def test_clean_merges_pass(repo):
    branch(repo, "obs/store", {"notes/tags.py": "TAGS = []\n", "notes/store.py": "# store\n"})
    branch(repo, "obs/api", {"notes/api.py": "# api with search\n"})
    write_plan(
        repo,
        task("store", ["notes/store.py", "notes/tags.py"]),
        task("api", ["notes/api.py"], depends_on=["store"]),
        test_command="test -f notes/tags.py && grep -q search notes/api.py",
    )
    before_refs, before_head = refs(repo), git(repo, "rev-parse", "HEAD")
    before_status = git(repo, "status", "--porcelain")
    check = merge.run(repo)
    assert [(b.task, b.status) for b in check.branches] == [("store", "merged"), ("api", "merged")]
    assert check.branches[0].files == ["notes/store.py", "notes/tags.py"]
    assert check.branches[0].outside == [] and check.branches[1].outside == []
    assert check.tests.status == "passed" and check.ok
    assert check.scratch is None  # removed after success
    assert worktrees(repo) == [str(repo.resolve())]
    assert list((repo.parent / "tmp").iterdir()) == []
    # Nothing changed: no branch moved, the main worktree is untouched.
    assert refs(repo) == before_refs
    assert git(repo, "rev-parse", "HEAD") == before_head
    assert git(repo, "status", "--porcelain") == before_status


def test_conflict_reported_and_remaining_branches_merge(repo):
    branch(repo, "obs/store", {"notes/store.py": "class NoteStore:\n    tags = True\n"})
    branch(repo, "obs/clash", {"notes/store.py": "class NoteStore:\n    tags = False\n"})
    branch(repo, "obs/export", {"notes/export.py": "def export(): ...\n"})
    write_plan(
        repo,
        task("store", ["notes/store.py"]),
        task("clash", ["notes/clash.py"], depends_on=["store"]),
        task("export", ["notes/export.py"]),
        test_command="test -f notes/export.py",
    )
    before = refs(repo)
    check = merge.run(repo)
    got = [(b.task, b.status, b.files) for b in check.branches]
    assert got == [
        ("store", "merged", ["notes/store.py"]),
        ("clash", "conflicted", ["notes/store.py"]),
        ("export", "merged", ["notes/export.py"]),
    ]
    assert check.branches[1].outside == ["notes/store.py"]  # clash does not own it
    assert check.tests.status == "passed"
    assert not check.ok
    # Kept after a failure, with store and export merged and no merge in progress.
    assert check.scratch is not None and check.scratch.is_dir()
    log = git(check.scratch, "log", "--format=%s", "-3")
    assert "Merge branch 'obs/export'" in log and "Merge branch 'obs/store'" in log
    assert "obs/clash" not in log
    assert git(check.scratch, "status", "--porcelain") == ""
    assert "class NoteStore:\n    tags = True\n" == (check.scratch / "notes/store.py").read_text()
    assert refs(repo) == before


def test_merge_commits_use_scratch_identity(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]))
    check = merge.run(repo, keep=True)
    author = git(check.scratch, "log", "-1", "--format=%an <%ae>").strip()
    assert author == "obs merge-check <obs-merge-check@localhost>"


def test_missing_branch(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]), task("b", ["notes/b.py"]))
    check = merge.run(repo)
    assert [(b.task, b.status) for b in check.branches] == [("a", "merged"), ("b", "missing")]
    assert not check.ok and check.scratch is not None


def test_failing_tests_keep_scratch(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]), test_command="echo boom; exit 3")
    check = merge.run(repo)
    assert check.tests.status == "failed" and check.tests.exit_code == 3
    assert "boom" in check.tests.output
    assert not check.ok and check.scratch.is_dir()


def test_no_test_command(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]), test_command=None)
    check = merge.run(repo)
    assert check.tests.status == "skipped" and check.ok and check.scratch is None


def test_test_timeout(tmp_path):
    result = merge.run_tests("echo started; sleep 5", tmp_path, timeout=0.5)
    assert result.status == "timeout" and result.exit_code is None


def test_keep_on_success(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]))
    check = merge.run(repo, keep=True)
    assert check.ok and check.scratch.is_dir() and check.scratch.name == "obs-merge-check"
    assert str(check.scratch) in worktrees(repo)


def test_outside_owns_reported_not_failed(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n", "README.md": "# Notes, edited by a\n"})
    write_plan(repo, task("a", ["notes/a.py"]))
    check = merge.run(repo)
    assert check.branches[0].outside == ["README.md"]
    assert check.ok


def test_changed_files_since_base_only(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    git(repo, "commit", "-q", "--allow-empty", "-m", "main moves on")
    (repo / "docs" / "api.md").write_text("# changed on main\n")
    git(repo, "commit", "-q", "-am", "main edits docs")
    assert merge.changed_files(repo, "main", "obs/a") == ["notes/a.py"]


def test_uncommitted_worktree_warning(repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]))
    wt = paths.worktree_path(repo, "a")
    git(repo, "worktree", "add", "-q", str(wt), "obs/a")
    (wt / "notes" / "a.py").write_text("half done\n")
    check = merge.run(repo)
    assert check.warnings == ["repo-obs-a has uncommitted changes; only commits are merged"]


def test_refuses_plan_errors(repo):
    write_plan(repo, task("a", ["notes/a.py"]), task("b", ["notes/a.py"]))
    with pytest.raises(launch.LaunchError, match="owned by more than one task"):
        merge.run(repo)
    assert worktrees(repo) == [str(repo.resolve())]


# obs merge-check


def test_cli_merge_check_pass(monkeypatch, repo):
    branch(repo, "obs/a", {"notes/a.py": "a\n"})
    write_plan(repo, task("a", ["notes/a.py"]))
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["merge-check"])
    assert result.exit_code == 0, result.output
    assert "Merge check onto main" in result.output
    assert "merged" in result.output and "1 changed" in result.output
    assert "Tests: passed (true)" in result.output
    assert "Merge check passed." in result.output


def test_cli_merge_check_conflict(monkeypatch, repo):
    branch(repo, "obs/a", {"notes/store.py": "one\n"})
    branch(repo, "obs/b", {"notes/store.py": "two\n", "README.md": "# b\n"})
    write_plan(
        repo, task("a", ["notes/store.py"]), task("b", ["notes/b.py"]),
        test_command="echo FAILED: 2 tests; exit 1",
    )  # fmt: skip
    monkeypatch.chdir(repo)
    result = runner.invoke(cli.app, ["merge-check"], terminal_width=160)
    assert result.exit_code == 1
    out = result.output
    assert "conflicted" in out and "notes/store.py" in out
    assert "Tests: failed, exit 1" in out and "FAILED: 2 tests" in out
    assert "warning: b changed 2 file(s) outside its owns: README.md, notes/store.py" in out
    assert "Scratch worktree kept at" in out and "Merge check failed." in out
