"""A thin wrapper over the tmux command line, called through subprocess.

Every call goes through `run`, so tests can replace it with a fake that records
the arguments and returns made-up pane ids.
"""

from __future__ import annotations

import os
import subprocess


class TmuxError(Exception):
    pass


def _run(args: list[str]) -> str:
    try:
        out = subprocess.run(["tmux", *args], capture_output=True, text=True)
    except FileNotFoundError:
        raise TmuxError("tmux is not installed") from None
    if out.returncode != 0:
        raise TmuxError(f"tmux {' '.join(args)}: {out.stderr.strip() or 'failed'}")
    return out.stdout


# Tests replace this with a fake: run(args) -> stdout.
run = _run


def has_session(name: str) -> bool:
    try:
        run(["has-session", "-t", f"={name}"])
    except TmuxError:
        return False
    return True


def new_session(name: str, cwd: str, width: int, height: int) -> str:
    """Start a detached session and return its first pane's id (%n)."""
    out = run(
        ["new-session", "-d", "-s", name, "-c", cwd, "-x", str(width), "-y", str(height),
         "-P", "-F", "#{pane_id}"]
    )
    return out.strip()


def split_window(
    target: str, cwd: str, vertical: bool = True, full: bool = False, lines: int | None = None
) -> str:
    """Split the pane `target` and return the new pane's id."""
    args = ["split-window", "-t", target, "-c", cwd, "-v" if vertical else "-h"]
    if full:
        args.append("-f")
    if lines is not None:
        args += ["-l", str(lines)]
    return run([*args, "-P", "-F", "#{pane_id}"]).strip()


def select_layout(target: str, layout: str) -> None:
    run(["select-layout", "-t", target, layout])


def set_pane_title(pane: str, title: str) -> None:
    run(["select-pane", "-t", pane, "-T", title])


def send_keys(pane: str, text: str, enter: bool = True) -> None:
    """Type `text` literally into the pane, then press Enter."""
    run(["send-keys", "-t", pane, "-l", text])
    if enter:
        run(["send-keys", "-t", pane, "Enter"])


def kill_session(name: str) -> None:
    run(["kill-session", "-t", f"={name}"])


def attach(name: str) -> None:
    """Attach to the session, or switch to it when already inside tmux."""
    verb = "switch-client" if os.environ.get("TMUX") else "attach-session"
    subprocess.run(["tmux", verb, "-t", f"={name}"])
