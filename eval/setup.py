"""Make a fresh repo for one comparison run, or freeze the planned split.

    uv run python eval/setup.py plan  --size small            # repo for `obs plan`
    uv run python eval/setup.py freeze --size small           # keep its plan.yaml
    uv run python eval/setup.py run   --size small --cond A --run 1
    uv run python eval/setup.py integrate --size small --cond C --run 1   # failed merge

Run repos go to ~/projects/obs-eval/<size>-<cond><run> (or --out). Each starts from
eval/starter/ with the size's scope and visible examples, in one commit on main.
`run` copies the frozen plan into .obs/plan.yaml: unchanged for condition C, merged
into one task for condition A. See eval/PROTOCOL.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jqsuite  # noqa: E402
import suite  # noqa: E402
import usage  # noqa: E402
from observatory import paths  # noqa: E402
from observatory import plan as plan_mod  # noqa: E402

OUT = Path("~/projects/obs-eval")
PLANS = HERE / "plans"
TEST_COMMAND = "python3 examples/run.py"
# Each size: its starter folder, the goal given to `obs plan`, and the suite pin.
TASKS = {
    "small": {
        "starter": HERE / "starter" / "jsonschema",
        "goal": "Implement jsonschema_lite.validate for every keyword in README.md's Scope, "
        "so that python3 examples/run.py passes",
        "suite_commit": suite.SUITE_COMMIT,
    },
    "big": {
        "starter": HERE / "starter" / "jq",
        "goal": "Implement jqlite, jq 1.8 in pure Python, covering everything in "
        "README.md's Scope, so that python3 examples/run.py passes",
        "suite_commit": jqsuite.JQ_COMMIT,
    },
}
IDENTITY = ["-c", "user.name=obs-eval", "-c", "user.email=obs-eval@localhost"]
MODELS = {"plan": "opus", "agents": "sonnet"}
CONDITIONS = {
    "A": "one agent, the plan merged into one task, relays off (--no-relay)",
    "C": "one agent per task of the plan, default relay limits",
}


class SetupError(Exception):
    pass


def git(args: list[str], cwd: Path) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if out.returncode != 0:
        raise SetupError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def make_repo(dest: Path, size: str) -> str:
    """Copy the starter for SIZE to DEST and commit it on main. Returns the commit."""
    if dest.exists():
        raise SetupError(f"{dest} already exists; pick another --run or remove it")
    if size not in TASKS:
        raise SetupError(f"unknown size {size!r}")
    examples = HERE / "examples" / f"{size}.json"
    if not examples.exists():
        raise SetupError(f"no visible examples for {size}: {examples}")
    starter = TASKS[size]["starter"]
    shutil.copytree(starter, dest, ignore=shutil.ignore_patterns("__pycache__"))
    if size in suite.SCOPES:  # the JSON Schema README lists the size's keywords
        words = "\n".join(f"- `{k}`" for k in suite.SCOPES[size]["keywords"])
        readme = dest / "README.md"
        readme.write_text(Template(readme.read_text()).substitute(keywords=words))
    shutil.copyfile(examples, dest / "examples" / "cases.json")
    git(["init", "-q", "-b", "main"], dest)
    git(["add", "-A"], dest)
    git([*IDENTITY, "commit", "-q", "-m", f"Starter for the {size} run"], dest)
    return git(["rev-parse", "HEAD"], dest)


def solo(plan: dict) -> dict:
    """Condition A's plan: every task of the frozen plan as steps of one task."""
    tasks = order(plan["tasks"])
    owns = sorted({f for t in tasks for f in t.get("owns") or []})
    reads = sorted({f for t in tasks for f in t.get("reads") or []} - set(owns))
    parts = "\n".join(
        f"{i}. {t['goal']} (done when: {t['done_when']})" for i, t in enumerate(tasks, 1)
    )
    task = {
        "name": "solo",
        "branch": "obs/solo",
        "goal": f"Do these parts in order; each is one or more steps:\n{parts}",
        "owns": owns,
        "reads": reads,
        "done_when": "every part's done-when holds: "
        + "; ".join(str(t["done_when"]) for t in tasks),
        "depends_on": [],
    }
    return {**plan, "tasks": [task]}


def order(tasks: list[dict]) -> list[dict]:
    """Tasks with every dependency before the tasks that need it (plan order otherwise)."""
    done: list[dict] = []
    names: set[str] = set()
    left = list(tasks)
    while left:
        ready = [t for t in left if set(t.get("depends_on") or []) <= names]
        if not ready:
            raise SetupError("the plan's dependencies form a cycle")
        done.append(ready[0])
        names.add(ready[0]["name"])
        left.remove(ready[0])
    return done


# The launch command puts the pinned (brew) Claude Code first on PATH; ask the same one.
LAUNCH_PATH_PREFIX = "/opt/homebrew/bin"


def claude_version() -> str | None:
    """The version the printed launch command will run (the transcripts confirm it)."""
    path = os.pathsep.join([LAUNCH_PATH_PREFIX, os.environ.get("PATH", "")])
    exe = shutil.which("claude", path=path) or "claude"
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None


def record(dest: Path, **fields: object) -> None:
    obs = paths.obs_dir(dest)
    obs.mkdir(parents=True, exist_ok=True)
    (obs / "eval.json").write_text(json.dumps(fields, indent=1) + "\n")
    paths.add_excludes(dest, [f"/{paths.OBS_DIR}/"])


def cmd_plan(size: str, out: Path) -> Path:
    dest = out / f"{size}-plan"
    commit = make_repo(dest, size)
    record(dest, size=size, cond="plan", starter_commit=commit, created=now())
    print(f"Made {dest}. Plan it once with Opus, then review the table:\n")
    print(f"  cd {dest}")
    cmd = ["obs", "plan", TASKS[size]["goal"], "--model", MODELS["plan"], "--test", TEST_COMMAND]
    print(f"  {shlex.join(cmd)}")
    print(f"\nThen: uv run python eval/setup.py freeze --size {size}")
    return dest


def cmd_freeze(size: str, out: Path) -> Path:
    src = out / f"{size}-plan"
    plan_file = paths.obs_dir(src) / "plan.yaml"
    if not plan_file.exists():
        raise SetupError(f"no plan at {plan_file}; run `obs plan` there first")
    plan = plan_mod.load_plan(plan_file)
    errors, _ = plan_mod.validate(plan, src)
    if errors:
        raise SetupError("the plan has errors: " + "; ".join(errors))
    target = PLANS / f"{size}.yaml"
    if target.exists():
        raise SetupError(f"{target} is already frozen; the protocol forbids re-planning")
    PLANS.mkdir(exist_ok=True)
    shutil.copyfile(plan_file, target)
    planner = usage.run_usage(src)
    planner.pop("dirs", None)
    (PLANS / f"{size}-planner-usage.json").write_text(json.dumps(planner, indent=1) + "\n")
    print(f"Froze {target} ({len(plan['tasks'])} tasks); planner cost ${planner['cost_usd']}")
    return target


def cmd_run(size: str, cond: str, run: int, out: Path, autocompact: str | None = None) -> Path:
    frozen = PLANS / f"{size}.yaml"
    if not frozen.exists():
        raise SetupError(f"no frozen plan {frozen}; run `plan` and `freeze` first")
    plan = plan_mod.load_plan(frozen)
    if cond == "A":
        plan = solo(plan)
    dest = out / f"{size}-{cond}{run}"
    commit = make_repo(dest, size)
    plan["base"] = "main"
    errors, _ = plan_mod.validate(plan, dest)
    if errors:
        shutil.rmtree(dest)
        raise SetupError("the plan does not fit the new repo: " + "; ".join(errors))
    record(
        dest, size=size, cond=cond, run=run, starter_commit=commit, created=now(),
        suite_commit=TASKS[size]["suite_commit"], claude_version=claude_version(),
        model=MODELS["agents"], condition=CONDITIONS[cond], autocompact=autocompact,
    )  # fmt: skip
    plan_mod.dump_plan(plan, paths.obs_dir(dest) / "plan.yaml")
    flags = " --no-relay" if cond == "A" else ""
    if autocompact:
        flags += f" --autocompact {autocompact}"
    print(f"Made {dest} ({CONDITIONS[cond]}). Start the run with:\n")
    launch = f"obs launch --model {MODELS['agents']}{flags}"
    print(f"  cd {dest} && PATH={LAUNCH_PATH_PREFIX}:$PATH {launch}")
    return dest


INTEGRATION_PROMPT = (
    "The task branches of this repo were merged here and the merge check failed. "
    "Make the merged code pass python3 examples/run.py, resolving any conflict "
    "markers. Commit when it passes."
)


def cmd_integrate(size: str, cond: str, run: int, out: Path) -> Path:
    """After a failed merge check (C only): merge every task branch on obs/integration."""
    from observatory import merge as merge_mod

    repo = out / f"{size}-{cond}{run}"
    plan = plan_mod.load_plan(paths.obs_dir(repo) / "plan.yaml")
    wt = paths.worktree_path(repo, "integration")
    git(["worktree", "add", "-q", "-b", "obs/integration", str(wt), plan["base"]], repo)
    ident = IDENTITY
    for task in merge_mod.merge_order(plan["tasks"]):
        b = task["branch"]
        if not paths.branch_exists(repo, b):
            continue
        merged = subprocess.run(
            ["git", *ident, "merge", "--no-ff", "--no-edit", b], cwd=wt, capture_output=True
        )
        if merged.returncode != 0:  # keep the conflict markers for the integration agent
            git(["add", "-A"], wt)
            git([*ident, "commit", "-q", "--no-edit", "-m", f"Merge {b} (conflicts left in)"], wt)
    print(f"Made {wt} on obs/integration. Start the integration agent there:\n")
    # The same flags obs launch gives the task agents.
    cmd = ["claude", "--strict-mcp-config", "--model", MODELS["agents"]]
    meta = json.loads((paths.obs_dir(repo) / "eval.json").read_text())
    if meta.get("autocompact"):
        cmd += ["--autocompact", meta["autocompact"]]
    cmd.append(INTEGRATION_PROMPT)
    print(f"  cd {wt} && PATH={LAUNCH_PATH_PREFIX}:$PATH {shlex.join(cmd)}")
    return wt


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["plan", "freeze", "run", "integrate"])
    ap.add_argument("--size", required=True, choices=sorted(TASKS))
    ap.add_argument("--cond", choices=sorted(CONDITIONS))
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--autocompact", default=None,
                    help="run: the agents' auto-compact window, e.g. 200k.")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    out = args.out.expanduser()
    out.mkdir(parents=True, exist_ok=True)
    try:
        if args.action == "plan":
            cmd_plan(args.size, out)
        elif args.action == "freeze":
            cmd_freeze(args.size, out)
        else:
            if not args.cond:
                ap.error(f"{args.action} needs --cond")
            if args.action == "run":
                cmd_run(args.size, args.cond, args.run, out, args.autocompact)
            else:
                cmd_integrate(args.size, args.cond, args.run, out)
    except (SetupError, plan_mod.PlanError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
