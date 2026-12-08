import pytest

from observatory import paths
from tests.conftest import git


def test_repo_root_from_subdir_and_worktree(repo, tmp_path):
    assert paths.repo_root(repo / "notes") == repo
    wt = tmp_path / "repo-obs-api"
    git(repo, "worktree", "add", "-q", str(wt), "-b", "obs/api")
    assert paths.repo_root(wt) == repo


def test_not_a_repo(tmp_path):
    with pytest.raises(paths.NotARepo):
        paths.repo_root(tmp_path)


def test_branches(repo):
    assert paths.current_branch(repo) == "main"
    assert paths.branch_exists(repo, "main")
    assert not paths.branch_exists(repo, "nope")
    git(repo, "checkout", "-q", "--detach")
    assert paths.current_branch(repo) is None


def test_tracked_files(repo):
    files = paths.tracked_files(repo)
    assert "notes/store.py" in files and "docs/api.md" in files


def test_add_excludes_is_idempotent(repo):
    assert paths.add_excludes(repo, [".obs/", ".work/"]) == [".obs/", ".work/"]
    assert paths.add_excludes(repo, [".obs/", "CLAUDE.local.md"]) == ["CLAUDE.local.md"]
    text = (repo / ".git" / "info" / "exclude").read_text()
    assert text.count(".obs/") == 1
    (repo / ".obs").mkdir()
    (repo / ".obs" / "plan.yaml").write_text("x")
    assert git(repo, "status", "--porcelain") == ""
