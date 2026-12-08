"""The `obs` command line."""

from __future__ import annotations

import shutil
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from observatory import doctor as doctor_mod
from observatory import paths
from observatory import plan as plan_mod

app = typer.Typer(no_args_is_help=True, add_completion=False)
console = Console()

PLAN_FILE = "plan.yaml"


@app.callback()
def main() -> None:
    """Run several Claude Code agents in parallel on one repo."""


@app.command()
def doctor(
    live: bool = typer.Option(
        False, "--live", help="Also run a real `claude -p` call (uses your account)."
    ),
) -> None:
    """Check git, tmux, claude and obs-probe, and run the Milestone 0 probes."""
    ok = doctor_mod.run(live=live)
    raise typer.Exit(0 if ok else 1)


def _cell(v: object) -> str:
    return "\n".join(map(str, v)) if isinstance(v, list) else str(v or "")


def print_plan(plan: dict, errors: list[str], warnings: list[str]) -> None:
    table = Table(title=f"Plan: {plan.get('goal')}", title_justify="left")
    for col in ("Task", "Branch", "Owns", "Reads", "Depends on", "Done when"):
        table.add_column(col, overflow="fold")
    keys = ("name", "branch", "owns", "reads", "depends_on", "done_when")
    for t in plan.get("tasks") or []:
        if isinstance(t, dict):
            table.add_row(*(_cell(t.get(k)) for k in keys))
    console.print(table)
    console.print(f"Base: {plan.get('base')}   Tests: {plan.get('test_command') or '-'}")
    for w in [*(plan.get("warnings") or []), *warnings]:
        console.print(f"[yellow]warning:[/] {w}")
    for e in errors:
        console.print(f"[red]error:[/] {e}")


@app.command()
def plan(
    goal: str = typer.Argument(..., help="What the agents should build, in one sentence."),
    agents: int = typer.Option(3, "--agents", "-n", min=1, max=8, help="Maximum tasks."),
    base: str = typer.Option(None, "--base", help="Base branch. Default: the current one."),
    test: str = typer.Option(None, "--test", help="Command that runs the tests."),
) -> None:
    """Propose a plan for GOAL and write it to .obs/plan.yaml."""
    try:
        root = paths.repo_root()
    except paths.NotARepo as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None
    base = base or paths.current_branch(root)
    if not base:
        console.print("[red]error:[/] HEAD is detached; pass --base BRANCH")
        raise typer.Exit(1)

    with console.status(f"Planning with claude -p (up to {plan_mod.PLANNER_TIMEOUT} s)..."):
        try:
            proposed = plan_mod.propose_plan(goal, root, agents, base, test, planner=PLANNER)
        except plan_mod.PlanError as e:
            console.print(f"[red]error:[/] {e}")
            raise typer.Exit(1) from None

    errors, warnings = plan_mod.validate(proposed, root, max_tasks=agents)
    obs = paths.obs_dir(root)
    path = obs / PLAN_FILE
    if path.exists():
        shutil.copyfile(path, path.with_name(PLAN_FILE + ".bak"))
    plan_mod.dump_plan(proposed, path)
    paths.add_excludes(root, [f"{paths.OBS_DIR}/"])

    print_plan(proposed, errors, warnings)
    rel = Path(paths.OBS_DIR) / PLAN_FILE
    if errors:
        console.print(f"\nWrote {rel} with {len(errors)} error(s). Fix it, then run `obs launch`.")
        raise typer.Exit(1)
    console.print(f"\nWrote {rel}. Edit it if needed, then run `obs launch`.")


# The planner `obs plan` uses. Tests replace it with a fake.
PLANNER = plan_mod.claude_planner
