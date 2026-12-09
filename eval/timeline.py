"""Score a run's code at every commit, to show score against time.

    uv run python eval/timeline.py RUN_REPO [--csv OUT]

For each commit on a task branch (in time order), the state at that moment is each
task branch's last commit so far, merged in plan order with `git merge-tree` (no
worktree is touched). A branch that conflicts at that moment is left out and named
in `conflicts`. Commits on obs/integration, made after a failed merge check
(eval/PROTOCOL.md), are scored as they are, except its merge commits. Condition A
has one branch, so its state is simply that branch's commit.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade  # noqa: E402
from observatory import merge as merge_mod  # noqa: E402
from observatory import paths  # noqa: E402
from observatory import plan as plan_mod  # noqa: E402

INTEGRATION = "obs/integration"
IDENTITY = ["-c", "user.name=obs-eval", "-c", "user.email=obs-eval@localhost"]
COLUMNS = ["t", "at", "branch", "commit", "score", "passed", "total", "merged", "conflicts"]


def git(args: list[str], repo: Path, check: bool = True) -> subprocess.CompletedProcess:
    out = subprocess.run(["git", *IDENTITY, *args], cwd=repo, capture_output=True)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.decode().strip()}")
    return out


def commits(
    repo: Path, base: str, branch: str, exclude: list[str] = (), merges: bool = True
) -> list[tuple[int, str]]:
    """(commit time, sha) for each commit on BRANCH since BASE, oldest first.

    Commits reachable from an EXCLUDE branch that exists are left out, and so are
    merge commits when MERGES is false.
    """
    if git(["rev-parse", "--verify", "--quiet", branch], repo, check=False).returncode != 0:
        return []
    others = [f"^{b}" for b in exclude
              if git(["rev-parse", "--verify", "--quiet", b], repo, check=False).returncode == 0]
    args = ["log", "--reverse", "--format=%ct %H", *([] if merges else ["--no-merges"]),
            branch, f"^{base}", *others]
    out = git(args, repo, check=False)
    if out.returncode != 0:
        return []
    rows = [line.split() for line in out.stdout.decode().splitlines() if line.strip()]
    return [(int(t), sha) for t, sha in rows]


def merged_commit(repo: Path, base_sha: str, heads: list[str]) -> tuple[str, list[str]]:
    """Merge HEADS into base one by one. Returns (commit, heads left out by conflicts)."""
    cur, conflicts = base_sha, []
    for h in heads:
        out = git(["merge-tree", "--write-tree", cur, h], repo, check=False)
        if out.returncode != 0:
            conflicts.append(h)
            continue
        tree = out.stdout.decode().split()[0]
        cur = git(["commit-tree", tree, "-p", cur, "-p", h, "-m", "obs-eval merge"], repo)
        cur = cur.stdout.decode().strip()
    return cur, conflicts


def tree_of(repo: Path, commit: str) -> str:
    return git(["rev-parse", f"{commit}^{{tree}}"], repo).stdout.decode().strip()


def checkout_tree(repo: Path, commit: str, dest: Path) -> None:
    data = git(["archive", "--format=tar", commit], repo).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def start_time(repo: Path) -> float | None:
    """The run's start: the first `launched` event in .obs/events.jsonl."""
    from observatory import relay

    try:
        lines = (paths.obs_dir(repo) / "events.jsonl").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("event") == "launched":
            return relay.ts(e.get("ts"))
    return None


def build(repo: Path, size: str, suite_path: Path | None = None, pin: bool = True) -> list[dict]:
    plan = plan_mod.load_plan(paths.obs_dir(repo) / "plan.yaml")
    base = plan.get("base") or "main"
    base_sha = git(["rev-parse", base], repo).stdout.decode().strip()
    tasks = merge_mod.merge_order(plan["tasks"])
    branches = [t["branch"] for t in tasks]
    events = sorted(
        (t, sha, b) for b in branches for t, sha in commits(repo, base, b)
    )  # fmt: skip
    start = start_time(repo)
    heads: dict[str, str] = {}
    cache: dict[str, dict] = {}
    rows = []

    def score(commit: str) -> dict:
        tree = tree_of(repo, commit)
        if tree not in cache:
            with tempfile.TemporaryDirectory(prefix="obs-timeline-") as tmp:
                checkout_tree(repo, commit, Path(tmp))
                cache[tree] = grade.grade(Path(tmp), size, suite_path, pin=pin)
        return cache[tree]

    def add(t: int, branch: str, sha: str, commit: str, conflicts: list[str]) -> None:
        g = score(commit)
        rows.append({
            "t": round(t - start) if start else None,
            "at": t,
            "branch": branch,
            "commit": sha[:10],
            "score": g["score"],
            "passed": g["passed"],
            "total": g["total"],
            "merged": len([b for b in branches if b in heads]) - len(conflicts),
            "conflicts": " ".join(c[:10] for c in conflicts),
        })  # fmt: skip

    for t, sha, b in events:
        heads[b] = sha
        current = [heads[x] for x in branches if x in heads]
        commit, conflicts = merged_commit(repo, base_sha, current)
        add(t, b, sha, commit, conflicts)
    # setup.py integrate merges the branches one by one; those merge commits are
    # partial states made in the same second, and the full merge is already the
    # last row above. Only the integration agent's own commits are scored.
    for t, sha in commits(repo, base, INTEGRATION, exclude=branches, merges=False):
        add(t, INTEGRATION, sha, sha, [])
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--size", default=None, help="Default: from .obs/eval.json.")
    ap.add_argument("--suite", type=Path, default=None)
    ap.add_argument("--csv", type=Path, default=None)
    args = ap.parse_args(argv)
    repo = args.repo.expanduser()
    size = args.size or json.loads((paths.obs_dir(repo) / "eval.json").read_text())["size"]
    rows = build(repo, size, args.suite)
    for r in rows:
        print(f"{r['t']!s:>6}s {r['branch']:20} {r['commit']} {r['score']:5}% "
              f"merged {r['merged']} {r['conflicts']}")
    if args.csv:
        write_csv(rows, args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
