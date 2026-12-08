"""obs merge-check: merge every task branch in a scratch worktree and run the tests.

See SPEC.md section 10. Nothing is pushed and no branch is changed: the merges
happen on a detached HEAD in a temporary worktree.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from observatory import launch, paths
from observatory import plan as plan_mod

TEST_TIMEOUT = 600
OUTPUT_TAIL = 30
# The scratch merge commits are thrown away; a fixed identity works in any setup
# and never borrows the user's.
IDENTITY = ["-c", "user.name=obs merge-check", "-c", "user.email=obs-merge-check@localhost"]


@dataclass
class BranchResult:
    task: str
    branch: str
    status: str  # merged, conflicted, missing
    files: list[str] = field(default_factory=list)  # changed (merged) or conflicting
    outside: list[str] = field(default_factory=list)  # changed files outside its owns


@dataclass
class TestResult:
    command: str | None
    status: str  # passed, failed, timeout, skipped
    exit_code: int | None = None
    output: str = ""


@dataclass
class MergeCheck:
    base: str
    branches: list[BranchResult]
    tests: TestResult
    scratch: Path | None  # kept scratch worktree, or None if removed
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(b.status == "merged" for b in self.branches) and self.tests.status in (
            "passed",
            "skipped",
        )


def merge_order(tasks: list[dict]) -> list[dict]:
    """Tasks in dependency order; ties keep plan order. Assumes no cycles."""
    done: list[dict] = []
    names: set[str] = set()
    pending = list(tasks)
    while pending:
        for t in pending:
            if all(d in names or d == t["name"] for d in t["depends_on"]):
                done.append(t)
                names.add(t["name"])
                pending.remove(t)
                break
        else:  # unknown dependency or cycle: validation reports it; keep plan order
            done.extend(pending)
            break
    return done


def changed_files(root: Path, base: str, branch: str) -> list[str]:
    """Files the branch changed since it left base."""
    out = paths.git(["diff", "--name-only", "--no-renames", f"{base}...{branch}"], root)
    return [line for line in out.stdout.splitlines() if line]


def outside_owns(owns: list[str], files: list[str]) -> list[str]:
    covered, _ = plan_mod.expand_owns(owns, files)
    return sorted(set(files) - covered)


def run_tests(command: str | None, cwd: Path, timeout: int = TEST_TIMEOUT) -> TestResult:
    if not command:
        return TestResult(None, "skipped")
    try:
        out = subprocess.run(
            command, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired as e:
        text = e.stdout or ""
        if isinstance(text, bytes):
            text = text.decode(errors="replace")
        return TestResult(command, "timeout", None, text)
    output = (out.stdout or "") + (out.stderr or "")
    status = "passed" if out.returncode == 0 else "failed"
    return TestResult(command, status, out.returncode, output)


def _merge(scratch: Path, branch: str) -> tuple[bool, list[str]]:
    """Merge one branch. Returns (merged, conflicting files)."""
    out = paths.git([*IDENTITY, "merge", "--no-ff", "--no-edit", branch], scratch, check=False)
    if out.returncode == 0:
        return True, []
    conflicts = paths.git(["diff", "--name-only", "--diff-filter=U"], scratch, check=False)
    files = [line for line in conflicts.stdout.splitlines() if line]
    paths.git(["merge", "--abort"], scratch, check=False)
    if not files:  # failed for another reason; show git's last line
        lines = (out.stderr or out.stdout).strip().splitlines()
        files = [lines[-1] if lines else "merge failed"]
    return False, files


def run(root: Path, keep: bool = False, test_timeout: int = TEST_TIMEOUT) -> MergeCheck:
    plan, warnings = launch.load_checked_plan(root)
    base = plan["base"]
    for wt in launch.agent_worktrees(root):
        if launch.uncommitted(wt):
            warnings.append(f"{wt.name} has uncommitted changes; only commits are merged")

    tmp = Path(tempfile.mkdtemp(prefix="obs-"))
    scratch = tmp / "obs-merge-check"
    out = paths.git(["worktree", "add", "--detach", str(scratch), base], root, check=False)
    if out.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise launch.LaunchError(f"git worktree add: {out.stderr.strip()}")

    results = []
    try:
        for task in merge_order(plan["tasks"]):
            branch = task["branch"]
            if not paths.branch_exists(root, branch):
                results.append(BranchResult(task["name"], branch, "missing"))
                continue
            changed = changed_files(root, base, branch)
            outside = outside_owns(task["owns"], changed)
            merged, conflicts = _merge(scratch, branch)
            if merged:
                results.append(BranchResult(task["name"], branch, "merged", changed, outside))
            else:
                results.append(
                    BranchResult(task["name"], branch, "conflicted", conflicts, outside)
                )
        tests = run_tests(plan.get("test_command"), scratch, test_timeout)
    except BaseException:
        _remove(root, scratch, tmp)
        raise

    check = MergeCheck(base, results, tests, scratch, warnings)
    if not keep and check.ok:
        _remove(root, scratch, tmp)
        check.scratch = None
    return check


def _remove(root: Path, scratch: Path, tmp: Path) -> None:
    paths.git(["worktree", "remove", "--force", str(scratch)], root, check=False)
    paths.git(["worktree", "prune"], root, check=False)
    shutil.rmtree(tmp, ignore_errors=True)
