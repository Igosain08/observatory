import json

import pytest

from observatory import plan as pm
from tests.conftest import git


def task(name, owns, depends_on=(), reads=(), **extra):
    t = {
        "name": name,
        "branch": f"obs/{name}",
        "goal": f"do {name}",
        "owns": list(owns),
        "reads": list(reads),
        "done_when": "tests pass",
        "depends_on": list(depends_on),
    }
    t.update(extra)
    return t


def make_plan(*tasks, base="main"):
    return {
        "goal": "add tags and search to notes",
        "base": base,
        "test_command": "python3 -m unittest -q",
        "tasks": list(tasks),
        "warnings": [],
    }


GOOD = make_plan(
    task("storage", ["notes/models.py", "notes/store.py", "tests/test_store.py"]),
    task("api", ["notes/api.py", "tests/test_api.py"], reads=["notes/store.py"]),
    task("docs", ["docs/api.md", "README.md"], depends_on=["api"]),
)


# Validation


def test_good_plan_is_valid(repo):
    assert pm.validate(GOOD, repo, max_tasks=3) == ([], [])


def test_overlapping_owns_literal(repo):
    p = make_plan(task("a", ["notes/store.py"]), task("b", ["notes/store.py", "notes/api.py"]))
    errors, _ = pm.validate(p, repo)
    assert errors == ["notes/store.py is owned by more than one task: a, b"]


def test_overlapping_owns_through_glob(repo):
    p = make_plan(task("a", ["notes/*.py"]), task("b", ["notes/api.py"]))
    errors, _ = pm.validate(p, repo)
    assert errors == ["notes/api.py is owned by more than one task: a, b"]


def test_overlapping_new_file(repo):
    p = make_plan(task("a", ["notes/tags.py"]), task("b", ["./notes/tags.py"]))
    errors, _ = pm.validate(p, repo)
    assert errors == ["notes/tags.py is owned by more than one task: a, b"]


def test_new_files_allowed(repo):
    p = make_plan(task("a", ["notes/tags.py", "tests/test_tags.py"]), task("b", ["notes/api.py"]))
    assert pm.validate(p, repo) == ([], [])


def test_glob_matching_nothing_warns(repo):
    p = make_plan(task("a", ["web/**/*.tsx"]))
    errors, warnings = pm.validate(p, repo)
    assert errors == []
    assert warnings == ["a: owns pattern 'web/**/*.tsx' matches no tracked file"]


def test_unknown_dependency(repo):
    p = make_plan(task("a", ["x.py"], depends_on=["ghost"]))
    errors, _ = pm.validate(p, repo)
    assert errors == ["a: depends on unknown task 'ghost'"]


def test_self_dependency(repo):
    p = make_plan(task("a", ["x.py"], depends_on=["a"]))
    errors, _ = pm.validate(p, repo)
    assert errors == ["a: depends on itself"]


def test_cycle(repo):
    p = make_plan(
        task("a", ["a.py"], depends_on=["c"]),
        task("b", ["b.py"], depends_on=["a"]),
        task("c", ["c.py"], depends_on=["b"]),
    )
    errors, _ = pm.validate(p, repo)
    assert len(errors) == 1
    assert errors[0].startswith("dependency cycle: ")
    chain = errors[0].removeprefix("dependency cycle: ").split(" -> ")
    assert chain[0] == chain[-1] and sorted(chain[:-1]) == ["a", "b", "c"]


@pytest.mark.parametrize("name", ["API", "1api", "api_v2", "a" * 22, "", "-x"])
def test_bad_name(repo, name):
    p = make_plan(task(name, ["x.py"]))
    errors, _ = pm.validate(p, repo)
    assert errors, name
    assert any("name" in e for e in errors)


@pytest.mark.parametrize("name", ["a", "api", "api-v2", "a" * 21])
def test_good_name(repo, name):
    assert pm.validate(make_plan(task(name, ["x.py"])), repo) == ([], [])


def test_duplicate_names_and_branches(repo):
    p = make_plan(task("a", ["x.py"]), task("a", ["y.py"]))
    errors, _ = pm.validate(p, repo)
    assert "a: name used by more than one task" in errors
    assert "branch obs/a is used by more than one task" in errors


def test_invalid_branch_name(repo):
    p = make_plan(task("a", ["x.py"], branch="obs/a..b"))
    errors, _ = pm.validate(p, repo)
    assert errors == ["a: 'obs/a..b' is not a valid branch name"]


def test_too_many_tasks(repo):
    errors, _ = pm.validate(GOOD, repo, max_tasks=2)
    assert errors == ["plan: 3 tasks, more than the maximum of 2"]
    assert pm.validate(GOOD, repo) == ([], [])  # launch passes no maximum


def test_missing_base_branch(repo):
    errors, _ = pm.validate(make_plan(task("a", ["x.py"]), base="develop"), repo)
    assert errors == ["base branch 'develop' does not exist"]


def test_bad_shapes(repo):
    bad_owns = task("a", [])
    bad_owns["owns"] = "notes/api.py"
    p = make_plan(bad_owns, "not a task", task("b", ["y.py"], goal=""))
    errors, _ = pm.validate(p, repo)
    assert "a: 'owns' must be a list of strings" in errors
    assert "task 2: must be a mapping" in errors
    assert "b: 'goal' must be a non-empty string" in errors
    assert pm.validate({"goal": "g", "base": "main", "tasks": []}, repo)[0] == [
        "plan: 'tasks' must be a non-empty list"
    ]


# Globs


@pytest.mark.parametrize(
    "pattern, path, hit",
    [
        ("notes/*.py", "notes/api.py", True),
        ("notes/*.py", "notes/sub/api.py", False),
        ("notes/**/*.py", "notes/api.py", True),
        ("notes/**/*.py", "notes/a/b/api.py", True),
        ("**/test_*.py", "tests/test_api.py", True),
        ("notes/", "notes/a/b.py", True),
        ("notes/", "notesx/b.py", False),
        ("notes/?pi.py", "notes/api.py", True),
        ("notes/api.py", "notes/api.pyc", False),
        ("docs/api.md", "docs/api.md", True),
    ],
)
def test_glob_to_regex(pattern, path, hit):
    assert bool(pm.glob_to_regex(pattern).match(path)) is hit


# Repo summary


def test_group_files_short_list_is_complete():
    lines = pm.group_files(["b.py", "notes/a.py", "notes/b.py"])
    assert lines == ["./", "  b.py", "notes/", "  a.py", "  b.py"]


def test_group_files_truncates_per_directory():
    files = [f"big/f{i:03}.py" for i in range(500)] + [f"small/s{i}.py" for i in range(3)]
    lines = pm.group_files(files, max_lines=50)
    assert len(lines) <= 50
    assert "small/" in lines and "  s0.py" in lines
    more = [line for line in lines if "more" in line]
    assert len(more) == 1 and more[0].startswith("  ... and ")
    shown_big = sum(1 for line in lines if line.startswith("  f"))
    assert more[0] == f"  ... and {500 - shown_big} more"


def test_group_files_too_many_directories():
    files = [f"d{i}/x.py" for i in range(30)]
    lines = pm.group_files(files, max_lines=10)
    assert len(lines) == 10
    assert lines[-1] == "... and 21 more directories"


def test_repo_summary(repo):
    (repo / "CLAUDE.md").write_text("x" * 5000)
    git(repo, "commit", "-q", "-am", "Long CLAUDE.md")
    s = pm.repo_summary(repo)
    assert "## CLAUDE.md" in s and "x" * 4000 + "\n[... truncated]" in s
    assert "x" * 4001 not in s
    assert "notes/\n  __init__.py\n  api.py" in s
    assert "## Recent commits\n\nLong CLAUDE.md\nNotes app" in s


# Prompt, parsing, retry


def test_prompt_contains_rules_and_summary():
    p = pm.build_prompt("add tags", 3, "SUMMARY", "main", None)
    assert "at most 3 tasks" in p
    assert "No file may be owned by two tasks" in p
    assert "Prefer fewer, larger tasks" in p
    assert "Goal: add tags" in p and p.rstrip().endswith("SUMMARY")
    assert "or null if there are none" in p
    assert "Test command: make test" in pm.build_prompt("g", 2, "", "main", "make test")
    assert "could not be parsed" in pm.build_prompt("g", 2, "", "main", None, "bad")


@pytest.mark.parametrize(
    "text",
    [
        '{"tasks": []}',
        'Here is the plan:\n```json\n{"tasks": []}\n```\nDone.',
        '```\n{"tasks": []}\n```',
        'Sure! {"tasks": []} Hope that helps.',
    ],
)
def test_parse_plan_text(text):
    assert pm.parse_plan_text(text) == {"tasks": []}


@pytest.mark.parametrize("text", ["no json here", "[1, 2]", '{"tasks": [}'])
def test_parse_plan_text_rejects(text):
    with pytest.raises(ValueError):
        pm.parse_plan_text(text)


class FakePlanner:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt, root):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def reply(plan):
    return json.dumps({k: v for k, v in plan.items() if k not in ("goal", "base")})


def test_propose_plan(repo):
    fake = FakePlanner(reply(GOOD))
    p = pm.propose_plan("add tags and search to notes", repo, 3, "main", planner=fake)
    assert p == GOOD
    assert list(p) == ["goal", "base", "test_command", "tasks", "warnings"]
    assert "notes/\n  __init__.py\n  api.py" in fake.prompts[0]


def test_propose_plan_retries_once(repo):
    fake = FakePlanner("I think the plan is...", reply(GOOD))
    p = pm.propose_plan("g", repo, 3, "main", planner=fake)
    assert len(fake.prompts) == 2
    assert "could not be parsed" in fake.prompts[1]
    assert len(p["tasks"]) == 3


def test_propose_plan_gives_up_after_retry(repo):
    fake = FakePlanner("nope", "still nope")
    with pytest.raises(pm.PlanError, match="after a retry"):
        pm.propose_plan("g", repo, 3, "main", planner=fake)


def test_normalize_fills_defaults_and_cli_wins():
    raw = {
        "goal": "planner's goal",
        "base": "dev",
        "test_command": "pytest",
        "tasks": [{"name": "api", "goal": "g", "owns": ["a.py"], "done_when": "ok"}],
        "warnings": "agree on /search",
    }
    p = pm.normalize(raw, "my goal", "main", "make test")
    assert (p["goal"], p["base"], p["test_command"]) == ("my goal", "main", "make test")
    (t,) = p["tasks"]
    assert list(t) == list(pm.TASK_KEYS)
    assert t["branch"] == "obs/api" and t["reads"] == [] and t["depends_on"] == []
    assert p["warnings"] == ["agree on /search"]
    assert pm.normalize(raw, "g", "main", None)["test_command"] == "pytest"


# plan.yaml


def test_dump_and_load_round_trip(tmp_path):
    path = tmp_path / ".obs" / "plan.yaml"
    pm.dump_plan(GOOD, path)
    assert pm.load_plan(path) == GOOD
    text = path.read_text()
    assert text.index("goal:") < text.index("base:") < text.index("tasks:")
    assert "  owns:\n  - notes/models.py\n  - notes/store.py\n" in text


def test_load_plan_errors(tmp_path):
    with pytest.raises(pm.PlanError, match="run `obs plan` first"):
        pm.load_plan(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("tasks: [")
    with pytest.raises(pm.PlanError, match="not valid YAML"):
        pm.load_plan(bad)
    bad.write_text("- a\n- b\n")
    with pytest.raises(pm.PlanError, match="mapping"):
        pm.load_plan(bad)


# The real planner, with subprocess faked


class Done:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_claude_planner_command_and_result(monkeypatch, tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["cwd"] = cmd, kw["cwd"]
        return Done(stdout=json.dumps({"is_error": False, "result": '{"tasks": []}'}))

    monkeypatch.setattr(pm.subprocess, "run", fake_run)
    assert pm.claude_planner("PROMPT", tmp_path) == '{"tasks": []}'
    assert seen["cwd"] == tmp_path
    cmd = seen["cmd"]
    assert cmd[:3] == ["claude", "-p", "PROMPT"]
    assert "--strict-mcp-config" in cmd
    assert cmd[cmd.index("--allowedTools") + 1] == "Read,Glob,Grep"
    assert cmd[cmd.index("--output-format") + 1] == "json"


@pytest.mark.parametrize(
    "done, match",
    [
        (Done(returncode=1, stderr="boom"), "exited 1: boom"),
        (Done(stdout="not json"), "printed no JSON"),
        (Done(stdout=json.dumps({"is_error": True, "result": "rate limited"})), "rate limited"),
        (Done(stdout=json.dumps({"is_error": False})), "no result text"),
    ],
)
def test_claude_planner_failures(monkeypatch, tmp_path, done, match):
    monkeypatch.setattr(pm.subprocess, "run", lambda cmd, **kw: done)
    with pytest.raises(pm.PlanError, match=match):
        pm.claude_planner("p", tmp_path)
