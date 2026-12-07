"""The `obs` command line."""

from __future__ import annotations

import typer

from observatory import doctor as doctor_mod

app = typer.Typer(no_args_is_help=True, add_completion=False)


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
