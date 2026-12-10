"""The `obs` command line."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from observatory import doctor as doctor_mod
from observatory import launch as launch_mod
from observatory import merge as merge_mod
from observatory import paths, tmux
from observatory import plan as plan_mod
from observatory import relay as relay_mod
from observatory import watch as watch_mod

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
    model: str = typer.Option(
        None, "--model", help="Model for the planner, e.g. opus. Default: your claude default."
    ),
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
            planner = PLANNER
            if model:
                planner = lambda prompt, r: PLANNER(prompt, r, model=model)  # noqa: E731
            proposed = plan_mod.propose_plan(goal, root, agents, base, test, planner=planner)
        except plan_mod.PlanError as e:
            console.print(f"[red]error:[/] {e}")
            raise typer.Exit(1) from None

    errors, warnings = plan_mod.validate(proposed, root, max_tasks=agents)
    obs = paths.obs_dir(root)
    path = obs / PLAN_FILE
    if path.exists():
        shutil.copyfile(path, path.with_name(PLAN_FILE + ".bak"))
    plan_mod.dump_plan(proposed, path)
    paths.add_excludes(root, [f"/{paths.OBS_DIR}/"])

    print_plan(proposed, errors, warnings)
    rel = Path(paths.OBS_DIR) / PLAN_FILE
    if errors:
        console.print(f"\nWrote {rel} with {len(errors)} error(s). Fix it, then run `obs launch`.")
        raise typer.Exit(1)
    console.print(f"\nWrote {rel}. Edit it if needed, then run `obs launch`.")


def _root() -> Path:
    try:
        return paths.repo_root()
    except paths.NotARepo as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None


def _limits(**raw: str) -> dict[str, int]:
    try:
        return launch_mod.parse_limits(raw)
    except ValueError as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None


D = launch_mod.LIMIT_DEFAULTS
MIN_GROWTH = typer.Option(
    D["min_growth"], help="Minimum token growth since the last restart before any relay."
)
SOFT = typer.Option(D["soft"], help="Past this many tokens, relay after a commit or a loop.")
HARD = typer.Option(D["hard"], help="Past this many tokens, relay at the next idle.")
REPEAT_READS = typer.Option(
    D["repeat_reads"], help="Reads of one file that count as a loop past --soft."
)
REPEAT_FAILS = typer.Option(
    D["repeat_fails"], help="Failures of one command that count as a loop past --soft."
)
NO_RELAY = typer.Option(
    False, "--no-relay", help="No relays from the policy. `obs relay` still works."
)
NO_CONTINUE = typer.Option(
    False, "--no-continue", help="No continue prompts to idle agents with steps left."
)


@app.command()
def launch(
    min_growth: str = MIN_GROWTH,
    soft: str = SOFT,
    hard: str = HARD,
    repeat_reads: str = REPEAT_READS,
    repeat_fails: str = REPEAT_FAILS,
    keep_mcp: bool = typer.Option(False, "--keep-mcp", help="Let agents load your MCP servers."),
    model: str = typer.Option(
        None, "--model", help="Model for every agent, e.g. sonnet. Default: your claude default."
    ),
    no_relay: bool = NO_RELAY,
    no_continue: bool = NO_CONTINUE,
    autocompact: str = typer.Option(
        None, "--autocompact",
        help="Claude Code's auto-compact window for every agent, e.g. 200k. Default: claude's.",
    ),
) -> None:
    """Create worktrees and agent files from .obs/plan.yaml and open the tmux session."""
    root = _root()
    limits = _limits(
        min_growth=min_growth, soft=soft, hard=hard,
        repeat_reads=repeat_reads, repeat_fails=repeat_fails,
    )
    size = shutil.get_terminal_size((200, 50))
    flags = ["--no-relay"] * no_relay + ["--no-continue"] * no_continue
    try:
        record = launch_mod.launch(
            root, limits, keep_mcp=keep_mcp, size=(size.columns, size.lines), model=model,
            say=lambda m: console.print(m, markup=False, highlight=False), watch_flags=flags,
            autocompact=autocompact,
        )
    except launch_mod.LaunchError as e:
        console.print(f"[red]error:[/] {e}", markup=True, highlight=False)
        raise typer.Exit(1) from None
    session = record["session"]
    for name, pane in record["agents"].items():
        console.print(f"{name}: pane {pane}, {paths.worktree_path(root, name)}", markup=False)
    if sys.stdin.isatty() and sys.stdout.isatty():
        tmux.attach(session)
    else:
        console.print(f"Started tmux session {session}. Attach with: tmux attach -t {session}")


@app.command()
def watch(
    min_growth: str = MIN_GROWTH,
    soft: str = SOFT,
    hard: str = HARD,
    repeat_reads: str = REPEAT_READS,
    repeat_fails: str = REPEAT_FAILS,
    no_relay: bool = NO_RELAY,
    no_continue: bool = NO_CONTINUE,
) -> None:
    """Dashboard and relay loop. Runs in the bottom pane."""
    root = _root()
    limits = _limits(
        min_growth=min_growth, soft=soft, hard=hard,
        repeat_reads=repeat_reads, repeat_fails=repeat_fails,
    )
    try:
        watch_mod.run(root, limits, relay_on=not no_relay, continue_on=not no_continue)
    except plan_mod.PlanError as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None


@app.command()
def relay(agent: str = typer.Argument(..., help="The agent to relay, as named in plan.yaml.")):
    """Force a relay for AGENT at its next idle (obs watch carries it out)."""
    root = _root()
    try:
        plan = plan_mod.load_plan(paths.obs_dir(root) / PLAN_FILE)
    except plan_mod.PlanError as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None
    names = [t.get("name") for t in plan.get("tasks") or [] if isinstance(t, dict)]
    if agent not in names:
        console.print(f"[red]error:[/] no agent {agent!r} in plan.yaml ({', '.join(names)})")
        raise typer.Exit(1)
    home = paths.obs_dir(root)
    try:
        msg = relay_mod.request_relay(str(home), agent)
    except relay_mod.RelayError as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None
    console.print(msg)
    if not watch_mod.watch_running(home):
        console.print(
            "[yellow]warning:[/] obs watch is not running; the relay starts when it runs."
        )


@app.command()
def stop() -> None:
    """Kill the tmux session. Worktrees and branches stay."""
    root = _root()
    session = paths.session_name(root)
    try:
        killed = launch_mod.stop(root)
    except tmux.TmuxError as e:
        console.print(f"[red]error:[/] {e}")
        raise typer.Exit(1) from None
    console.print(f"Stopped {session}." if killed else f"No tmux session {session} running.")


@app.command()
def clean(
    force: bool = typer.Option(False, "--force", help="Remove even with uncommitted changes."),
) -> None:
    """Remove the agent worktrees. Branches stay."""
    root = _root()
    try:
        removed = launch_mod.clean(root, force=force, say=console.print)
    except launch_mod.LaunchError as e:
        console.print(f"[red]error:[/] {e}", highlight=False)
        raise typer.Exit(1) from None
    for wt in removed:
        console.print(f"Removed {wt}", markup=False)
    if not removed:
        console.print("No agent worktrees to remove.")


RESULT_STYLE = {"merged": "green", "conflicted": "red", "missing": "yellow"}


@app.command("merge-check")
def merge_check(
    keep: bool = typer.Option(False, "--keep", help="Keep the scratch worktree afterwards."),
) -> None:
    """Merge all task branches in a scratch worktree and run the tests."""
    root = _root()
    try:
        with console.status("Merging task branches in a scratch worktree..."):
            check = merge_mod.run(root, keep=keep)
    except launch_mod.LaunchError as e:
        console.print(f"[red]error:[/] {e}", highlight=False)
        raise typer.Exit(1) from None

    table = Table(title=f"Merge check onto {check.base}", title_justify="left")
    for col in ("Task", "Branch", "Result", "Files", "Outside owns"):
        table.add_column(col, overflow="fold")
    for b in check.branches:
        if b.status == "merged":
            files = f"{len(b.files)} changed"
        elif b.status == "conflicted":
            files = "\n".join(b.files)
        else:
            files = "branch not found"
        table.add_row(
            b.task, b.branch, f"[{RESULT_STYLE[b.status]}]{b.status}[/]", files,
            "\n".join(b.outside) or "-",
        )  # fmt: skip
    console.print(table)

    t = check.tests
    if t.status == "skipped":
        console.print("Tests: [yellow]skipped[/] (no test_command in plan.yaml)")
    elif t.status == "passed":
        console.print(f"Tests: [green]passed[/] ({t.command})", highlight=False)
    else:
        how = "timed out" if t.status == "timeout" else f"failed, exit {t.exit_code}"
        console.print(f"Tests: [red]{how}[/] ({t.command})", highlight=False)
        tail = t.output.rstrip().splitlines()[-merge_mod.OUTPUT_TAIL :]
        if tail:
            console.print("\n".join(tail), markup=False, highlight=False)

    for b in check.branches:
        if b.outside:
            console.print(
                f"[yellow]warning:[/] {b.task} changed {len(b.outside)} file(s) outside its "
                f"owns: {', '.join(b.outside)}",
                highlight=False,
            )
    for w in check.warnings:
        console.print(f"[yellow]warning:[/] {w}", highlight=False)
    if check.scratch:
        console.print(f"Scratch worktree kept at {check.scratch}", markup=False)
    console.print("Merge check passed." if check.ok else "[red]Merge check failed.[/]")
    raise typer.Exit(0 if check.ok else 1)


# The planner `obs plan` uses. Tests replace it with a fake.
PLANNER = plan_mod.claude_planner
