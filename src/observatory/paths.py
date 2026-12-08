"""Where things live: the main repo root, the .obs directory, git excludes."""

from __future__ import annotations

import subprocess
from pathlib import Path

OBS_DIR = ".obs"


class NotARepo(Exception):
    pass


def git(args: list[str], cwd: Path | str, check: bool = True) -> subprocess.CompletedProcess:
    """Run git and capture its output as text."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def common_git_dir(cwd: Path | str = ".") -> Path:
    try:
        out = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd)
    except (subprocess.CalledProcessError, FileNotFoundError, NotADirectoryError):
        raise NotARepo(f"{Path(cwd).resolve()} is not inside a git repo") from None
    return Path(out.stdout.strip())


def repo_root(cwd: Path | str = ".") -> Path:
    """The main worktree's root, also when called from inside a linked worktree."""
    common = common_git_dir(cwd)
    if common.name == ".git":
        return common.parent
    # Unusual layouts (bare repo, separate git dir): fall back to the current worktree.
    out = git(["rev-parse", "--show-toplevel"], cwd)
    return Path(out.stdout.strip())


def obs_dir(root: Path) -> Path:
    return root / OBS_DIR


def current_branch(root: Path) -> str | None:
    out = git(["symbolic-ref", "--quiet", "--short", "HEAD"], root, check=False)
    return out.stdout.strip() or None


def branch_exists(root: Path, branch: str) -> bool:
    out = git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], root, check=False)
    return out.returncode == 0


def tracked_files(root: Path) -> list[str]:
    out = git(["ls-files", "-z"], root)
    return [p for p in out.stdout.split("\0") if p]


def add_excludes(root: Path, patterns: list[str]) -> list[str]:
    """Add patterns to .git/info/exclude (shared by every worktree). Returns those added."""
    path = common_git_dir(root) / "info" / "exclude"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text() if path.exists() else ""
    present = {line.strip() for line in text.splitlines()}
    added = [p for p in patterns if p not in present]
    if added:
        if text and not text.endswith("\n"):
            text += "\n"
        path.write_text(text + "".join(f"{p}\n" for p in added))
    return added
