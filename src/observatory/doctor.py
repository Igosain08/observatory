"""`obs doctor`: check the tools Observatory needs and probe the platform."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.table import Table

PROBE_BUDGET_MS = 100
SAMPLE_STATUSLINE = {
    "session_id": "doctor",
    "cwd": "/tmp",
    "workspace": {"current_dir": "/tmp"},
    "context_window": {"used_percentage": 42.4, "total_input_tokens": 84210},
}
LIVE_PROMPT = "List the files in the current directory, then reply with just the word ok."
LIVE_TOOLS = "Read,Glob,Grep"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    warn: bool = False  # passed, but worth a look


def _run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, **kwargs)


def check_tool(name: str, version_args: list[str]) -> Check:
    path = shutil.which(name)
    if path is None:
        return Check(name, False, "not found on PATH")
    try:
        out = _run([path, *version_args])
    except (OSError, subprocess.SubprocessError) as e:
        return Check(name, False, f"{path}: {e}")
    text = (out.stdout or out.stderr).strip().splitlines()
    version = text[0] if text else "(no version output)"
    if out.returncode != 0:
        return Check(name, False, f"{path}: exit {out.returncode}: {version}")
    return Check(name, True, version)


def probe_command() -> list[str]:
    path = shutil.which("obs-probe")
    return [path] if path else [sys.executable, "-m", "observatory.probe"]


def check_probe_on_path() -> Check:
    path = shutil.which("obs-probe")
    if path is None:
        return Check("obs-probe on PATH", False, "not found; run `uv tool install --editable .`")
    return Check("obs-probe on PATH", True, path)


def check_probe_smoke() -> Check:
    """Run obs-probe statusline on a sample payload in debug mode."""
    name = "obs-probe statusline"
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / ".obs"
        env = {**os.environ, "OBS_AGENT": "doctor", "OBS_HOME": str(home), "OBS_PROBE_DEBUG": "1"}
        cmd = [*probe_command(), "statusline"]
        payload = json.dumps(SAMPLE_STATUSLINE)
        try:
            # Untimed warm-up: the first run after install compiles bytecode.
            _run(cmd, input=payload, env={**env, "OBS_PROBE_DEBUG": "0"}, cwd=tmp)
            start = time.perf_counter()
            out = _run(cmd, input=payload, env=env, cwd=tmp)
        except (OSError, subprocess.SubprocessError) as e:
            return Check(name, False, str(e))
        ms = (time.perf_counter() - start) * 1000
        line = out.stdout.strip()
        if out.returncode != 0:
            return Check(name, False, f"exit {out.returncode}: {out.stderr.strip()}")
        if line != "doctor · ctx 84k 42%":
            return Check(name, False, f"unexpected output {line!r}")
        if not (home / "probe-debug.jsonl").is_file():
            return Check(name, False, "debug mode wrote no probe-debug.jsonl")
        detail = f"{line!r} in {ms:.0f} ms (budget {PROBE_BUDGET_MS} ms)"
        return Check(name, True, detail, warn=ms > PROBE_BUDGET_MS)


def check_claude_print() -> Check:
    """Item 7: a real `claude -p` call with read-only tools allowed."""
    name = "claude -p (live)"
    claude = shutil.which("claude")
    if claude is None:
        return Check(name, False, "claude not found")
    cmd = [claude, "-p", LIVE_PROMPT, "--output-format", "json", "--allowedTools", LIVE_TOOLS]
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "hello.txt").write_text("hi\n")
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=180, cwd=tmp)
        except (OSError, subprocess.SubprocessError) as e:
            return Check(name, False, str(e))
    if out.returncode != 0:
        return Check(name, False, f"exit {out.returncode}: {out.stderr.strip()[:200]}")
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return Check(name, False, f"not one JSON object: {out.stdout[:200]!r}")
    if not isinstance(data, dict) or "result" not in data:
        return Check(name, False, f"no `result` field: {str(data)[:200]}")
    denials = data.get("permission_denials") or []
    detail = f"keys: {', '.join(sorted(data))}; result={str(data['result'])[:40]!r}"
    if denials:
        detail += f"; {len(denials)} permission denial(s)"
    return Check(name, True, detail, warn=bool(denials))


def collect(live: bool = False) -> list[Check]:
    checks = [
        check_tool("git", ["--version"]),
        check_tool("tmux", ["-V"]),
        check_tool("claude", ["--version"]),
        check_probe_on_path(),
        check_probe_smoke(),
    ]
    if live:
        checks.append(check_claude_print())
    return checks


def run(live: bool = False, console: Console | None = None) -> bool:
    console = console or Console()
    checks = collect(live=live)
    table = Table(title="obs doctor", show_lines=False)
    table.add_column("")
    table.add_column("Check")
    table.add_column("Result")
    for c in checks:
        mark = "[red]FAIL[/]" if not c.ok else "[yellow]WARN[/]" if c.warn else "[green]ok[/]"
        table.add_row(mark, c.name, c.detail)
    console.print(table)
    if not live:
        console.print("Run `obs doctor --live` to also test `claude -p` (one real API call).")
    return all(c.ok for c in checks)
