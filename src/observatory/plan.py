"""The splitter: repo summary, planner prompt, plan validation, plan.yaml.

See SPEC.md section 5. The planner is any callable that takes a prompt and the
repo root and returns the model's text; `claude_planner` runs `claude -p`, and
tests pass a fake one so they make no API calls.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import yaml

from observatory import paths

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,20}")
CLAUDE_MD_MAX = 4000
FILE_LINES_MAX = 400
COMMITS = 10
PLANNER_TOOLS = "Read,Glob,Grep"
PLANNER_TIMEOUT = 300
TASK_KEYS = ("name", "branch", "goal", "owns", "reads", "done_when", "depends_on")
LIST_KEYS = ("owns", "reads", "depends_on")
TEXT_KEYS = ("name", "branch", "goal", "done_when")

Planner = Callable[[str, Path], str]


class PlanError(Exception):
    """The plan could not be produced or read at all (as opposed to validation errors)."""


# Repo summary


def group_files(files: list[str], max_lines: int = FILE_LINES_MAX) -> list[str]:
    """Files grouped under their directory, at most `max_lines` lines.

    When the full list is too long, every directory keeps the same number of files
    (as many as fit) and gets a "... and N more" line for the rest.
    """
    groups: dict[str, list[str]] = {}
    for f in sorted(files):
        d, _, name = f.rpartition("/")
        groups.setdefault(d + "/" if d else "./", []).append(name)

    def render(cap: int | None) -> list[str]:
        lines = []
        for d, names in groups.items():
            lines.append(d)
            shown = names if cap is None else names[:cap]
            lines += [f"  {n}" for n in shown]
            if len(shown) < len(names):
                lines.append(f"  ... and {len(names) - len(shown)} more")
        return lines

    full = render(None)
    if len(full) <= max_lines:
        return full
    for cap in range(max(len(n) for n in groups.values()), -1, -1):
        lines = render(cap)
        if len(lines) <= max_lines:
            return lines
    # Too many directories even with no files shown: list directories with counts.
    lines = [f"{d} ({len(n)} files)" for d, n in groups.items()]
    if len(lines) > max_lines:
        lines = lines[: max_lines - 1] + [f"... and {len(lines) - max_lines + 1} more directories"]
    return lines


def repo_summary(root: Path) -> str:
    parts = []
    claude_md = root / "CLAUDE.md"
    if claude_md.is_file():
        text = claude_md.read_text(errors="replace")
        if len(text) > CLAUDE_MD_MAX:
            text = text[:CLAUDE_MD_MAX] + "\n[... truncated]"
        parts.append(f"## CLAUDE.md\n\n{text.strip()}")
    files = paths.tracked_files(root)
    parts.append(f"## Files ({len(files)} tracked)\n\n" + "\n".join(group_files(files)))
    log = paths.git(["log", f"-{COMMITS}", "--format=%s"], root, check=False)
    subjects = log.stdout.strip() if log.returncode == 0 else ""
    parts.append("## Recent commits\n\n" + (subjects or "(none)"))
    return "\n\n".join(parts)


# Prompt and planner


EXAMPLE = {
    "goal": "<the goal>",
    "base": "<base branch>",
    "test_command": "<command that runs the tests, or null>",
    "tasks": [
        {
            "name": "api",
            "branch": "obs/api",
            "goal": "<what this task builds>",
            "owns": ["src/api/export.py", "tests/api/test_export.py"],
            "reads": ["src/core/report.py"],
            "done_when": "<a concrete check, such as a test that passes>",
            "depends_on": [],
        }
    ],
    "warnings": ["<interfaces the tasks must agree on, or other risks>"],
}


def build_prompt(
    goal: str,
    max_tasks: int,
    summary: str,
    base: str,
    test_command: str | None,
    parse_error: str | None = None,
) -> str:
    if test_command:
        test_line = f"Test command: {test_command} (use this as test_command)."
    else:
        test_line = (
            "Set test_command to the command that runs this repo's tests, or null if "
            "there are none."
        )
    retry = ""
    if parse_error:
        retry = (
            f"\nYour previous reply could not be parsed as JSON ({parse_error}). "
            "Reply with the JSON object only.\n"
        )
    return f"""You are planning parallel work for several coding agents on one git repository.
Each agent works at the same time as the others, in its own git worktree on its own branch.
{retry}
Goal: {goal}
Base branch: {base}
{test_line}

Rules:
- Split the goal into at most {max_tasks} tasks that can be built in parallel.
- Give each task a short lowercase name (a letter, then letters, digits or hyphens; at
  most 21 characters), a goal, the files it owns, the files it only reads, a concrete
  done-when check, and its dependencies (names of other tasks).
- No file may be owned by two tasks. Shared files go in one task's "owns" and the
  others' "reads", with a warning describing the agreed interface.
- Every task's done-when must be checkable inside that task's own worktree, which
  holds only the base branch plus that task's own changes. A task that depends on
  another builds and tests against the agreed interface from the warnings, using a
  minimal stand-in where needed; the real integration is checked later by a merge
  check, not by any one task.
- Prefer fewer, larger tasks over many small ones. If the goal cannot be split
  safely, return one task.
- Paths are relative to the repository root. "owns" may use globs (* within one
  directory, ** across directories) and may name new files that do not exist yet.
- Use branch "obs/<name>" for each task.
- You may open files with the Read, Glob and Grep tools to understand the code. Do
  not change anything.

Reply with one JSON object only, no other text, in this shape:
{json.dumps(EXAMPLE, indent=2)}

# Repository summary

{summary}
"""


def claude_planner(prompt: str, root: Path, model: str | None = None) -> str:
    """Run `claude -p` in the repo root with read-only tools and return its result text."""
    cmd = [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "json",
        "--allowedTools",
        PLANNER_TOOLS,
        "--strict-mcp-config",
    ]
    if model:
        cmd += ["--model", model]
    try:
        out = subprocess.run(
            cmd, cwd=root, capture_output=True, text=True, timeout=PLANNER_TIMEOUT
        )
    except FileNotFoundError:
        raise PlanError("claude not found on PATH") from None
    except subprocess.TimeoutExpired:
        raise PlanError(f"claude -p took longer than {PLANNER_TIMEOUT} s") from None
    if out.returncode != 0:
        raise PlanError(f"claude -p exited {out.returncode}: {out.stderr.strip()[:300]}")
    try:
        data = json.loads(out.stdout)
    except ValueError:
        raise PlanError(f"claude -p printed no JSON: {out.stdout.strip()[:300]}") from None
    if data.get("is_error"):
        raise PlanError(f"claude -p failed: {data.get('result') or data.get('subtype')}")
    result = data.get("result")
    if not isinstance(result, str):
        raise PlanError("claude -p output has no result text")
    return result


def parse_plan_text(text: str) -> dict:
    """The JSON object in the model's reply. Raises ValueError if there is none."""
    s = text.strip()
    fence = re.search(r"```(?:json)?\s*\n(.*?)```", s, re.DOTALL)
    if fence:
        s = fence.group(1).strip()
    elif not s.startswith("{"):
        start, end = s.find("{"), s.rfind("}")
        if start == -1 or end < start:
            raise ValueError("no JSON object found")
        s = s[start : end + 1]
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def normalize(raw: dict, goal: str, base: str, test_command: str | None) -> dict:
    """Put a planner reply into plan.yaml's shape and key order.

    The goal, base and --test given on the command line win over the reply. Missing
    lists become empty and a missing branch becomes obs/<name>. Wrong types are kept
    as they are, for `validate` to report.
    """
    tasks = raw.get("tasks")
    out_tasks = []
    if isinstance(tasks, list):
        for t in tasks:
            if not isinstance(t, dict):
                out_tasks.append(t)
                continue
            task = {k: t.get(k) for k in TASK_KEYS}
            for k in LIST_KEYS:
                if task[k] is None:
                    task[k] = []
            if not task["branch"] and isinstance(task["name"], str):
                task["branch"] = f"obs/{task['name']}"
            out_tasks.append(task)
    warnings = raw.get("warnings")
    if isinstance(warnings, str):
        warnings = [warnings]
    return {
        "goal": goal,
        "base": base,
        "test_command": test_command or raw.get("test_command") or None,
        "tasks": out_tasks if isinstance(tasks, list) else tasks,
        "warnings": warnings or [],
    }


def propose_plan(
    goal: str,
    root: Path,
    max_tasks: int,
    base: str,
    test_command: str | None = None,
    planner: Planner = claude_planner,
) -> dict:
    """Ask the planner for a plan, retrying once if the reply does not parse."""
    summary = repo_summary(root)
    prompt = build_prompt(goal, max_tasks, summary, base, test_command)
    text = planner(prompt, root)
    try:
        raw = parse_plan_text(text)
    except ValueError as e:
        prompt = build_prompt(goal, max_tasks, summary, base, test_command, parse_error=str(e))
        text = planner(prompt, root)
        try:
            raw = parse_plan_text(text)
        except ValueError as e2:
            raise PlanError(
                f"planner reply is not JSON after a retry ({e2}): {text[:300]}"
            ) from None
    return normalize(raw, goal, base, test_command)


# Validation


def glob_to_regex(pattern: str) -> re.Pattern:
    """`*` and `?` stay within one directory, `**` spans any number of them.

    A pattern ending in "/" names a directory and matches everything below it.
    """
    if pattern.endswith("/"):
        pattern += "**"
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def is_glob(pattern: str) -> bool:
    return any(c in pattern for c in "*?") or pattern.endswith("/")


def clean_path(p: str) -> str:
    return p[2:] if p.startswith("./") else p


def expand_owns(patterns: list[str], files: list[str]) -> tuple[set[str], list[str]]:
    """Files the patterns cover: matching tracked files, plus literal new paths.

    Returns (covered paths, glob patterns that matched no tracked file).
    """
    covered: set[str] = set()
    unmatched = []
    for raw in patterns:
        pat = clean_path(raw)
        if is_glob(pat):
            rx = glob_to_regex(pat)
            hits = {f for f in files if rx.match(f)}
            if not hits:
                unmatched.append(raw)
            covered |= hits
        else:
            covered.add(pat)  # an existing file, or a new one the task will create
    return covered, unmatched


def find_cycle(deps: dict[str, list[str]]) -> list[str] | None:
    """A dependency cycle as [a, b, ..., a], or None. Unknown names are ignored."""
    color: dict[str, int] = {}
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        color[n] = 1
        stack.append(n)
        for m in deps.get(n, []):
            if m not in deps:
                continue
            if color.get(m) == 1:
                return stack[stack.index(m) :] + [m]
            if color.get(m) is None:
                found = visit(m)
                if found:
                    return found
        stack.pop()
        color[n] = 2
        return None

    for n in deps:
        if color.get(n) is None:
            found = visit(n)
            if found:
                return found
    return None


def _check_shape(plan: dict, errors: list[str]) -> list[dict]:
    """Report wrong types and return the tasks that are well-formed enough to check."""
    for key in ("goal", "base"):
        if not isinstance(plan.get(key), str) or not plan.get(key):
            errors.append(f"plan: {key!r} must be a non-empty string")
    if plan.get("test_command") is not None and not isinstance(plan["test_command"], str):
        errors.append("plan: 'test_command' must be a string or null")
    if not isinstance(plan.get("warnings", []), list):
        errors.append("plan: 'warnings' must be a list")
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        errors.append("plan: 'tasks' must be a non-empty list")
        return []
    good = []
    for i, t in enumerate(tasks, 1):
        if not isinstance(t, dict):
            errors.append(f"task {i}: must be a mapping")
            continue
        label = t.get("name") if isinstance(t.get("name"), str) else f"task {i}"
        ok = True
        for k in TEXT_KEYS:
            if not isinstance(t.get(k), str) or not t.get(k).strip():
                errors.append(f"{label}: {k!r} must be a non-empty string")
                ok = ok and k not in ("name", "branch")
        for k in LIST_KEYS:
            v = t.get(k, [])
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                errors.append(f"{label}: {k!r} must be a list of strings")
                ok = False
        if ok:
            good.append(t)
    return good


def validate(plan: dict, root: Path, max_tasks: int | None = None) -> tuple[list[str], list[str]]:
    """Check a plan against SPEC.md section 5. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(plan, dict):
        return ["plan: must be a mapping"], warnings
    tasks = _check_shape(plan, errors)
    all_tasks = plan.get("tasks") if isinstance(plan.get("tasks"), list) else []

    if max_tasks is not None and len(all_tasks) > max_tasks:
        errors.append(f"plan: {len(all_tasks)} tasks, more than the maximum of {max_tasks}")

    names = [t["name"] for t in tasks]
    for name in names:
        if not NAME_RE.fullmatch(name):
            errors.append(f"{name}: bad name; use [a-z][a-z0-9-]{{0,20}}")
    for name in sorted({n for n in names if names.count(n) > 1}):
        errors.append(f"{name}: name used by more than one task")

    branches = [t["branch"] for t in tasks]
    for b in sorted({b for b in branches if branches.count(b) > 1}):
        errors.append(f"branch {b} is used by more than one task")
    for t in tasks:
        ok = paths.git(["check-ref-format", "--branch", t["branch"]], root, check=False)
        if ok.returncode != 0:
            errors.append(f"{t['name']}: {t['branch']!r} is not a valid branch name")

    known = set(names)
    deps = {}
    for t in tasks:
        deps[t["name"]] = t["depends_on"]
        for d in t["depends_on"]:
            if d == t["name"]:
                errors.append(f"{t['name']}: depends on itself")
            elif d not in known:
                errors.append(f"{t['name']}: depends on unknown task {d!r}")
    cycle = find_cycle({n: [d for d in ds if d != n] for n, ds in deps.items()})
    if cycle:
        errors.append("dependency cycle: " + " -> ".join(cycle))

    files = paths.tracked_files(root)
    owners: dict[str, list[str]] = {}
    for t in tasks:
        covered, unmatched = expand_owns(t["owns"], files)
        for f in covered:
            owners.setdefault(f, []).append(t["name"])
        for pat in unmatched:
            warnings.append(f"{t['name']}: owns pattern {pat!r} matches no tracked file")
    for f in sorted(owners):
        if len(owners[f]) > 1:
            errors.append(f"{f} is owned by more than one task: {', '.join(owners[f])}")

    base = plan.get("base")
    if isinstance(base, str) and base and not paths.branch_exists(root, base):
        errors.append(f"base branch {base!r} does not exist")

    return errors, warnings


# plan.yaml


def dump_plan(plan: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        plan, sort_keys=False, allow_unicode=True, default_flow_style=False, width=88
    )
    path.write_text(text)


def load_plan(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text())
    except FileNotFoundError:
        raise PlanError(f"{path} not found; run `obs plan` first") from None
    except yaml.YAMLError as e:
        raise PlanError(f"{path} is not valid YAML: {e}") from None
    if not isinstance(data, dict):
        raise PlanError(f"{path} must hold a mapping")
    return data
