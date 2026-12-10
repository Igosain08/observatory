"""obs launch, obs stop, obs clean: worktrees, per-agent files, tmux layout.

See SPEC.md sections 3 and 6.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from string import Template

from observatory import paths, state, tmux
from observatory import plan as plan_mod

PLAN_FILE = "plan.yaml"
PANES_FILE = "panes.json"
WORK_DIR = ".work"
SETTINGS_REL = ".claude/settings.local.json"
# Anchored with a leading slash, so they match only at the worktree root and never
# hide a nested file of the same name (an unanchored CLAUDE.local.md once hid a template).
EXCLUDES = [f"/{paths.OBS_DIR}/", f"/{WORK_DIR}/", "/CLAUDE.local.md"]
WATCH_LINES = 10
BACKUP_SUFFIX = ".obs-backup"
# Tagged so the probe and relay know it came from Observatory, not the user.
START_PROMPT = (
    "[obs-relay start] Read your brief and STATUS.md, then plan and start the first step."
)

HOOKS = {
    "UserPromptSubmit": "obs-probe hook prompt",
    "Stop": "obs-probe hook stop",
    "SessionStart": "obs-probe hook session-start",
    "Notification": "obs-probe hook notification",
    "PostToolUse": "obs-probe hook post-tool",
    "PostToolUseFailure": "obs-probe hook post-tool",
}
STATUS_LINE = {"type": "command", "command": "obs-probe statusline", "refreshInterval": 5}


class LaunchError(Exception):
    pass


# Limits (SPEC.md section 4)

# (option name, default) in the order they are passed on to `obs watch`.
LIMIT_DEFAULTS = {
    "min_growth": "60k",
    "soft": "150k",
    "hard": "220k",
    "repeat_reads": "3",
    "repeat_fails": "3",
}


def parse_tokens(value: str | int) -> int:
    """'150k' -> 150000, '42' -> 42. Raises ValueError on anything else."""
    text = str(value).strip().lower()
    mult = 1000 if text.endswith("k") else 1
    digits = text[:-1] if mult == 1000 else text
    if not digits.isdigit():
        raise ValueError(f"{value!r} is not a whole number (a 'k' suffix is allowed)")
    return int(digits) * mult


def parse_limits(raw: dict[str, str | int]) -> dict[str, int]:
    limits = {k: parse_tokens(raw.get(k, d)) for k, d in LIMIT_DEFAULTS.items()}
    if limits["soft"] > limits["hard"]:
        raise ValueError(f"--soft ({limits['soft']}) is larger than --hard ({limits['hard']})")
    return limits


def _fmt_tokens(n: int) -> str:
    return f"{n // 1000}k" if n >= 1000 and n % 1000 == 0 else str(n)


def limits_args(limits: dict[str, int]) -> list[str]:
    args: list[str] = []
    for k in LIMIT_DEFAULTS:
        args += ["--" + k.replace("_", "-"), _fmt_tokens(limits[k])]
    return args


# The plan


def load_checked_plan(root: Path) -> tuple[dict, list[str]]:
    """Load plan.yaml and validate it. Raises LaunchError while errors remain."""
    try:
        plan = plan_mod.load_plan(paths.obs_dir(root) / PLAN_FILE)
    except plan_mod.PlanError as e:
        raise LaunchError(str(e)) from None
    errors, warnings = plan_mod.validate(plan, root)
    if errors:
        lines = "\n".join(f"  {e}" for e in errors)
        raise LaunchError(f"plan.yaml has errors; fix them and run `obs launch` again:\n{lines}")
    return plan, warnings


# Worktrees


def _same(a: str | Path, b: str | Path) -> bool:
    return Path(a).resolve() == Path(b).resolve()


def ensure_worktree(root: Path, task: dict, base: str) -> tuple[Path, list[str]]:
    """Create the task's worktree, or reuse it. Returns (path, notes for the user)."""
    wt = paths.worktree_path(root, task["name"])
    branch = task["branch"]
    for tree in paths.list_worktrees(root):
        if _same(tree["worktree"], wt):
            have = str(tree.get("branch", "")).removeprefix("refs/heads/")
            if have != branch:
                raise LaunchError(
                    f"{wt} is a worktree on {have or 'a detached HEAD'}, not {branch}; "
                    "run `obs clean` or move it"
                )
            return wt, [f"{task['name']}: reusing worktree {wt}"]
    if wt.exists():
        raise LaunchError(f"{wt} exists but is not a worktree of this repo; move it away")
    if paths.branch_exists(root, branch):
        args = ["worktree", "add", str(wt), branch]
        notes = [f"{task['name']}: branch {branch} already exists, reusing it"]
    else:
        args = ["worktree", "add", str(wt), "-b", branch, base]
        notes = []
    out = paths.git(args, root, check=False)
    if out.returncode != 0:
        raise LaunchError(f"git {' '.join(args)}: {out.stderr.strip()}")
    return wt, notes


# Per-agent files


def template(file: str, **values: str) -> str:
    text = resources.files("observatory").joinpath("templates", file).read_text()
    return Template(text).substitute(values)


def _bullets(items: list[str], empty: str = "- none") -> str:
    return "\n".join(f"- {i}" for i in items) if items else empty


def brief(plan: dict, task: dict) -> str:
    others = []
    for t in plan["tasks"]:
        if t["name"] != task["name"]:
            owns = ", ".join(t["owns"]) or "no files"
            others.append(f'"{t["name"]}" (branch {t["branch"]}) owns: {owns}')
    return template(
        "BRIEF.md",
        name=task["name"],
        overall_goal=plan.get("goal") or "",
        branch=task["branch"],
        base=plan["base"],
        test_command=plan.get("test_command") or "none given",
        goal=task["goal"],
        owns=_bullets(task["owns"]),
        reads=_bullets(task["reads"]),
        done_when=task["done_when"],
        depends_on=_bullets(task["depends_on"]),
        warnings=_bullets(plan.get("warnings") or []),
        others=_bullets(others),
    )


def merge_settings(path: Path) -> list[str]:
    """Add the status line and hooks to a settings file, keeping what is there."""
    notes: list[str] = []
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text() or "{}")
        except ValueError as e:
            raise LaunchError(f"{path} is not valid JSON ({e}); fix or remove it") from None
        if not isinstance(data, dict):
            raise LaunchError(f"{path} is not a JSON object; fix or remove it")
    old = data.get("statusLine")
    if old and old.get("command") != STATUS_LINE["command"]:
        notes.append(f"{path}: replaced status line {old.get('command')!r}")
    data["statusLine"] = dict(STATUS_LINE)
    hooks = data.setdefault("hooks", {})
    for event, command in HOOKS.items():
        groups = hooks.setdefault(event, [])
        present = any(
            h.get("command") == command
            for g in groups if isinstance(g, dict)
            for h in g.get("hooks", []) if isinstance(h, dict)
        )
        if not present:
            groups.append({"hooks": [{"type": "command", "command": command}]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")
    return notes


def write_agent_files(plan: dict, task: dict, wt: Path, home: Path) -> list[str]:
    """Write BRIEF.md, STATUS.md (if missing), obs.json, CLAUDE.local.md and settings."""
    work = wt / WORK_DIR
    work.mkdir(exist_ok=True)
    (work / "BRIEF.md").write_text(brief(plan, task))
    notes = []
    status = work / "STATUS.md"
    if status.exists():
        notes.append(f"{task['name']}: kept existing {WORK_DIR}/STATUS.md")
    else:
        status.write_text(template("STATUS.md", name=task["name"]))
    obs_json = {"agent": task["name"], "home": str(home)}
    (work / "obs.json").write_text(json.dumps(obs_json) + "\n")
    # The template has another name: a repo that excludes CLAUDE.local.md would hide it.
    (wt / "CLAUDE.local.md").write_text(template("claude-local.md", name=task["name"]))
    return notes + merge_settings(wt / SETTINGS_REL)


def add_excludes(root: Path) -> None:
    paths.add_excludes(root, EXCLUDES)
    if not paths.is_ignored(root, SETTINGS_REL):
        paths.add_excludes(root, [f"/{SETTINGS_REL}"])


# Workspace trust


def claude_config_path() -> Path:
    """Claude Code's global config file: ~/.claude.json, or under $CLAUDE_CONFIG_DIR."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(base) / ".claude.json" if base else Path.home() / ".claude.json"


def pre_trust(root: Path) -> str | None:
    """Mark the repo as trusted so agents skip the "trust this folder" dialog.

    Claude Code keys trust by the main repo root, also for sessions started in a
    linked worktree (seen in M3), so one entry covers every agent. Uses the
    undocumented `projects.<path>.hasTrustDialogAccepted` field. Before changing
    the file it copies it to `<file>.obs-backup`. Running sessions also rewrite
    the file, so it is read, changed and renamed into place at once.
    Returns a line describing the change, or None if the repo was already trusted.
    """
    path = claude_config_path()
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        data = {}
    except ValueError as e:
        raise LaunchError(f"{path} is not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise LaunchError(f"{path} is not a JSON object")
    key = str(root.resolve())
    projects = data.setdefault("projects", {})
    entry = projects.setdefault(key, {})
    if entry.get("hasTrustDialogAccepted") is True:
        return None
    before = "absent"
    if "hasTrustDialogAccepted" in entry:
        before = json.dumps(entry["hasTrustDialogAccepted"])
    entry["hasTrustDialogAccepted"] = True
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if path.exists():
        shutil.copy2(path, backup)  # keeps the file's permissions
    tmp = path.with_name(f"{path.name}.obs-{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.chmod(tmp, path.stat().st_mode & 0o777 if path.exists() else 0o600)
    os.replace(tmp, path)
    saved = f"backup in {backup}" if backup.exists() else "new file, no backup"
    return (
        f"changed {path}: projects[{json.dumps(key)}].hasTrustDialogAccepted "
        f"{before} -> true ({saved})"
    )


# tmux


def agent_command(
    wt: Path, name: str, home: Path, keep_mcp: bool, model: str | None = None,
    autocompact: str | None = None,
) -> str:
    claude = ["claude"] if keep_mcp else ["claude", "--strict-mcp-config"]
    if model:
        claude += ["--model", model]
    if autocompact:
        claude += ["--autocompact", autocompact]
    return (
        f"cd {shlex.quote(str(wt))} && OBS_AGENT={shlex.quote(name)} "
        f"OBS_HOME={shlex.quote(str(home))} {shlex.join(claude)} {shlex.quote(START_PROMPT)}"
    )


def watch_command(root: Path, limits: dict[str, int], flags: list[str] | None = None) -> str:
    args = ["obs", "watch", *limits_args(limits), *(flags or [])]
    return f"cd {shlex.quote(str(root))} && {shlex.join(args)}"


# claude --autocompact takes "auto" or a size; claude checks the 100k-1M range.
AUTOCOMPACT_RE = re.compile(r"^(auto|\d+(\.\d+)?[kKmM]?)$")


@dataclass
class Agent:
    name: str
    branch: str
    worktree: Path


def open_tmux(
    session: str,
    root: Path,
    agents: list[Agent],
    home: Path,
    limits: dict[str, int],
    keep_mcp: bool,
    size: tuple[int, int],
    model: str | None = None,
    watch_flags: list[str] | None = None,
    autocompact: str | None = None,
) -> dict:
    """One tiled pane per agent and a full-width watch pane at the bottom."""
    width, height = size
    panes: dict[str, str] = {}
    first = tmux.new_session(session, str(agents[0].worktree), width, height)
    panes[agents[0].name] = first
    for a in agents[1:]:
        panes[a.name] = tmux.split_window(first, str(a.worktree))
        tmux.select_layout(first, "tiled")  # keep room for the next split
    tmux.select_layout(first, "tiled")
    watch = tmux.split_window(first, str(root), vertical=True, full=True, lines=WATCH_LINES)
    tmux.run(["set-option", "-t", session, "pane-border-status", "top"])
    for a in agents:
        tmux.set_pane_title(panes[a.name], a.name)
    tmux.set_pane_title(watch, "obs watch")
    for a in agents:
        cmd = agent_command(a.worktree, a.name, home, keep_mcp, model, autocompact)
        tmux.send_keys(panes[a.name], cmd)
    tmux.send_keys(watch, watch_command(root, limits, watch_flags))
    return {"session": session, "agents": panes, "watch": watch}


# Commands


def launch(
    root: Path,
    limits: dict[str, int],
    keep_mcp: bool = False,
    size: tuple[int, int] = (200, 50),
    say: Callable[[str], None] = print,
    model: str | None = None,
    watch_flags: list[str] | None = None,
    autocompact: str | None = None,
) -> dict:
    """Create worktrees and agent files, open tmux. Returns the panes record."""
    if autocompact is not None and not AUTOCOMPACT_RE.match(autocompact):
        raise LaunchError(f"--autocompact {autocompact}: use auto or a size like 200k")
    plan, warnings = load_checked_plan(root)
    for w in warnings:
        say(f"warning: {w}")
    session = paths.session_name(root)
    if not shutil.which("tmux"):
        raise LaunchError("tmux is not installed")
    if tmux.has_session(session):
        raise LaunchError(f"tmux session {session} is already running; run `obs stop` first")

    home = paths.obs_dir(root).resolve()
    add_excludes(root)
    agents = []
    for task in plan["tasks"]:
        wt, notes = ensure_worktree(root, task, plan["base"])
        notes += write_agent_files(plan, task, wt, home)
        for n in notes:
            say(n)
        agents.append(Agent(task["name"], task["branch"], wt))

    change = pre_trust(root)
    if change:
        say(change)
    for a in agents:
        state.update_state(str(home), a.name, lambda s, n=a.name: _reset(s, n))
    try:
        record = open_tmux(
            session, root, agents, home, limits, keep_mcp, size, model, watch_flags,
            autocompact,
        )
    except tmux.TmuxError as e:
        raise LaunchError(str(e)) from None
    (home / PANES_FILE).write_text(json.dumps(record, indent=1) + "\n")
    for a in agents:
        state.append_event(
            str(home), a.name, "launched",
            branch=a.branch, worktree=str(a.worktree), pane=record["agents"][a.name],
            **({"autocompact": autocompact} if autocompact else {}),
        )
    return record


def _reset(s: dict, name: str) -> None:
    s.clear()
    s.update(state.blank_state(name))


def stop(root: Path) -> bool:
    """Kill the tmux session. Returns False if there was none."""
    session = paths.session_name(root)
    (paths.obs_dir(root) / PANES_FILE).unlink(missing_ok=True)
    if not tmux.has_session(session):
        return False
    tmux.kill_session(session)
    return True


def agent_worktrees(root: Path) -> list[Path]:
    """Linked worktrees named <repo>-obs-<name> next to the repo."""
    prefix = f"{root.name}-obs-"
    parent = root.resolve().parent
    found = []
    for tree in paths.list_worktrees(root):
        p = Path(tree["worktree"]).resolve()
        if p.parent == parent and p.name.startswith(prefix):
            found.append(p)
    return found


def uncommitted(wt: Path) -> list[str]:
    out = paths.git(["status", "--porcelain"], wt, check=False)
    return [line for line in out.stdout.splitlines() if line.strip()]


def clean(root: Path, force: bool = False, say: Callable[[str], None] = print) -> list[Path]:
    """Remove the agent worktrees. Branches stay. Returns the removed paths."""
    session = paths.session_name(root)
    if tmux.has_session(session):
        raise LaunchError(f"tmux session {session} is still running; run `obs stop` first")
    trees = agent_worktrees(root)
    if not force:
        dirty = {wt: uncommitted(wt) for wt in trees}
        dirty = {wt: lines for wt, lines in dirty.items() if lines}
        if dirty:
            parts = []
            for wt, lines in dirty.items():
                shown = "\n".join(f"    {line}" for line in lines[:10])
                more = f"\n    ... and {len(lines) - 10} more" if len(lines) > 10 else ""
                parts.append(f"  {wt}:\n{shown}{more}")
            raise LaunchError(
                "uncommitted changes; commit them or run `obs clean --force`:\n" + "\n".join(parts)
            )
    removed = []
    for wt in trees:
        args = ["worktree", "remove", *(["--force"] if force else []), str(wt)]
        out = paths.git(args, root, check=False)
        if out.returncode != 0:
            say(f"could not remove {wt}: {out.stderr.strip()}")
            continue
        removed.append(wt)
    paths.git(["worktree", "prune"], root, check=False)
    return removed
