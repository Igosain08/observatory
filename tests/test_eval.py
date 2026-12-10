"""The comparison scripts in eval/, on fixture data: no suite clone, no API calls."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import git

EVAL = Path(__file__).resolve().parent.parent / "eval"
sys.path.insert(0, str(EVAL))

import chart  # noqa: E402
import grade  # noqa: E402
import report  # noqa: E402
import setup as eval_setup  # noqa: E402
import suite  # noqa: E402
import timeline  # noqa: E402
import usage  # noqa: E402

TINY = {"files": ["type", "minimum"], "keywords": ["type", "minimum"]}

TYPE_FILE = {
    "description": "type",
    "tests": [
        {
            "description": "integer",
            "schema": {"type": "integer"},
            "tests": [
                {"description": "int", "data": 1, "valid": True},
                {"description": "float", "data": 1.5, "valid": False},
            ],
        },
        {"description": "old draft only", "compatibility": "<=7",
         "schema": {"type": "integer"}, "tests": [{"description": "x", "data": 1, "valid": True}]},
        {"description": "uses properties", "schema": {"properties": {"a": {"type": "string"}}},
         "tests": [{"description": "x", "data": {}, "valid": True}]},
    ],
}  # fmt: skip
MINIMUM_FILE = {
    "description": "minimum",
    "tests": [
        {
            "description": "minimum 2",
            "schema": {"minimum": 2},
            "tests": [
                {"description": "above", "data": 3, "valid": True},
                {"description": "below", "data": 1, "valid": False},
            ],
        },
        {"description": "format tagged", "tags": ["format-assertion"], "schema": {"minimum": 0},
         "tests": [{"description": "x", "data": 1, "valid": True}]},
    ],
}  # fmt: skip

GOOD = '''
def validate(instance, schema):
    if schema.get("type") == "integer":
        ok = isinstance(instance, int) and not isinstance(instance, bool)
        ok = ok or (isinstance(instance, float) and instance.is_integer())
        if not ok:
            return False
    if "minimum" in schema and isinstance(instance, (int, float)):
        return instance >= schema["minimum"]
    return True
'''


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    """A fake suite clone with two files, and a 'tiny' size that grades them."""
    root = tmp_path / "suite"
    tests = root / "validation" / "tests"
    tests.mkdir(parents=True)
    (tests / "type.json").write_text(json.dumps(TYPE_FILE))
    (tests / "minimum.json").write_text(json.dumps(MINIMUM_FILE))
    monkeypatch.setitem(suite.SCOPES, "tiny", TINY)
    return root


def checkout(tmp_path, code: str, name="co") -> Path:
    co = tmp_path / name
    (co / "jsonschema_lite").mkdir(parents=True)
    (co / "jsonschema_lite" / "__init__.py").write_text(code)
    return co


# suite.py


@pytest.mark.parametrize(
    "compat, ok",
    [
        (None, True), ("7", True), ("2019", True), ("9999", False), ("<=2019", False),
        ("=2020", True), ("=3,7,<=2020", True), ("3,<=4", False), ("<=3,7", True),
        ("6,<=2019", False),
    ],
)  # fmt: skip
def test_compatible_with_2020(compat, ok):
    assert suite.compatible(compat) is ok


def test_keywords_walks_subschemas():
    s = {"type": "object", "properties": {"type": {"minimum": 1}},
         "allOf": [True, {"not": {"const": {"enum": 1}}}], "enum": [{"pattern": 1}]}  # fmt: skip
    assert suite.keywords(s) == {"type", "properties", "minimum", "allOf", "not", "const", "enum"}
    assert suite.keywords(False) == set()


def test_load_cases_keeps_only_cases_in_scope(tiny):
    cases = suite.load_cases("tiny", tiny)
    assert [(c["file"], c["test"]) for c in cases] == [
        ("type", "int"), ("type", "float"), ("minimum", "above"), ("minimum", "below"),
    ]  # fmt: skip


def test_small_scope_lists_its_files_as_keywords():
    small = suite.SCOPES["small"]
    assert set(small["files"]) - {"boolean_schema"} <= set(small["keywords"])


def test_check_pin(tiny):
    with pytest.raises(suite.SuiteError, match="not the pinned"):
        suite.check_pin(tiny)
    with pytest.raises(suite.SuiteError, match="not a JSON-Schema-Test-Suite"):
        suite.check_pin(tiny / "validation")


# grade.py


def test_grade_good_checkout(tmp_path, tiny):
    g = grade.grade(checkout(tmp_path, GOOD), "tiny", tiny, pin=False)
    assert (g["passed"], g["total"], g["score"], g["error"]) == (4, 4, 100.0, None)
    assert g["by_file"] == {"type": [2, 2], "minimum": [2, 2]}


def test_grade_stub_and_wrong_results(tmp_path, tiny):
    stub = checkout(tmp_path, "def validate(i, s):\n    raise NotImplementedError\n", "stub")
    assert grade.grade(stub, "tiny", tiny, pin=False)["passed"] == 0
    always = checkout(tmp_path, "def validate(i, s):\n    return True\n", "always")
    assert grade.grade(always, "tiny", tiny, pin=False)["passed"] == 2
    truthy = checkout(tmp_path, "def validate(i, s):\n    return 1\n", "truthy")
    assert grade.grade(truthy, "tiny", tiny, pin=False)["passed"] == 0  # not a bool


def test_grade_import_error(tmp_path, tiny):
    broken = checkout(tmp_path, "import nonexistent_module\n", "broken")
    g = grade.grade(broken, "tiny", tiny, pin=False)
    assert g["passed"] == 0 and "import failed" in g["error"]


def test_grade_times_out_one_test(tmp_path, tiny, monkeypatch):
    monkeypatch.setenv("OBS_EVAL_PER_TEST", "1")
    hang = "\n_v = validate\ndef validate(i, s):\n    while i == 1.5: pass\n    return _v(i, s)\n"
    code = GOOD + hang
    g = grade.grade(checkout(tmp_path, code, "slow"), "tiny", tiny, pin=False)
    assert g["passed"] == 3  # only the 1.5 case hangs, and fails


def test_grade_ignores_prints(tmp_path, tiny):
    code = GOOD.replace("def validate(instance, schema):",
                        "def validate(instance, schema):\n    print('[true, true]')")  # fmt: skip
    assert grade.grade(checkout(tmp_path, code, "loud"), "tiny", tiny, pin=False)["passed"] == 4


# usage.py


def transcript(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def call(mid, model="claude-sonnet-5-5", out=10, cw=100, cr=1000, side=False, ts="2026-12-08T10:00:00Z"):  # noqa: E501
    return {"type": "assistant", "sessionId": "s", "timestamp": ts, "isSidechain": side,
            "message": {"id": mid, "model": model, "usage": {
                "input_tokens": 1, "cache_creation_input_tokens": cw,
                "cache_read_input_tokens": cr, "output_tokens": out}}}  # fmt: skip


def test_usage_counts_each_message_once(tmp_path):
    projects = tmp_path / "projects"
    repo = Path("/x/obs-eval/small-C1")
    base = usage.encode(repo)
    transcript(projects / f"{base}-obs-core" / "a.jsonl", [
        {"type": "user", "version": "2.1.304"},
        call("m1", out=5), call("m1", out=10), call("m2", cr=50_000),
        {"type": "system", "subtype": "compact_boundary", "uuid": "u1"},
    ])  # fmt: skip
    transcript(projects / f"{base}-obs-core" / "a" / "subagents" / "s.jsonl",
               [call("m3", side=True, cr=900_000)])  # fmt: skip
    transcript(projects / f"{base}0-obs-core" / "b.jsonl", [call("other")])  # small-C10
    transcript(projects / base / "p.jsonl", [call("plan", model="claude-opus-5-5")])

    dirs = usage.run_dirs(repo, projects)
    assert [d.name for d in dirs] == [base, f"{base}-obs-core"]
    u = usage.run_usage(repo, projects)
    core = next(d for d in u["dirs"] if d["dir"].endswith("-obs-core"))
    assert core["calls"] == 3 and core["compactions"] == 1 and core["versions"] == ["2.1.304"]
    assert core["peak_context"] == 1 + 100 + 50_000  # the subagent is not the agent's context
    assert u["calls"] == 4 and u["output"] == 10 + 10 + 10 + 10
    sonnet = 3 * (1 * 2.00 + 100 * 2.50 + 10 * 10.00) + (49_000 + 899_000) * 0.10
    opus = 1 * 4.00 + 100 * 5.00 + 1000 * 0.20 + 10 * 20.00
    assert u["cost_usd"] == round((sonnet + opus) / 1e6, 2)


def test_cost_unknown_model():
    assert usage.cost({"gpt": {"calls": 1, "input": 1, "cache_write": 0, "cache_read": 0,
                               "output": 0}}) is None  # fmt: skip


# setup.py


PLAN = {
    "goal": "validator",
    "base": "main",
    "test_command": "python3 examples/run.py",
    "tasks": [
        {"name": "objects", "branch": "obs/objects", "goal": "object keywords",
         "owns": ["jsonschema_lite/objects.py"], "reads": ["jsonschema_lite/core.py"],
         "done_when": "objects pass", "depends_on": ["core"]},
        {"name": "core", "branch": "obs/core", "goal": "dispatcher and type",
         "owns": ["jsonschema_lite/__init__.py", "jsonschema_lite/core.py"], "reads": [],
         "done_when": "type passes", "depends_on": []},
    ],
    "warnings": ["core exposes check(instance, schema)"],
}  # fmt: skip


def test_solo_merges_the_plan_in_dependency_order():
    s = eval_setup.solo(PLAN)
    (t,) = s["tasks"]
    assert t["name"] == "solo" and t["branch"] == "obs/solo" and t["depends_on"] == []
    assert t["owns"] == ["jsonschema_lite/__init__.py", "jsonschema_lite/core.py",
                         "jsonschema_lite/objects.py"]  # fmt: skip
    assert t["reads"] == []
    assert t["goal"].index("1. dispatcher") < t["goal"].index("2. object keywords")
    assert "type passes; objects pass" in t["done_when"]
    assert s["warnings"] == PLAN["warnings"] and s["goal"] == PLAN["goal"]


def test_order_rejects_a_cycle():
    tasks = [{"name": "a", "depends_on": ["b"]}, {"name": "b", "depends_on": ["a"]}]
    with pytest.raises(eval_setup.SetupError, match="cycle"):
        eval_setup.order(tasks)


def test_make_repo_and_run(tmp_path, monkeypatch):
    plans = tmp_path / "plans"
    plans.mkdir()
    from observatory import plan as plan_mod

    plan_mod.dump_plan(PLAN, plans / "small.yaml")
    monkeypatch.setattr(eval_setup, "PLANS", plans)
    monkeypatch.setattr(eval_setup, "claude_version", lambda: "2.1.0 (Claude Code)")

    a = eval_setup.cmd_run("small", "A", 1, tmp_path)
    assert a == tmp_path / "small-A1"
    readme = (a / "README.md").read_text()
    assert "- `multipleOf`" in readme and "$keywords" not in readme
    assert json.loads((a / "examples" / "cases.json").read_text())[0]["description"]
    assert git(a, "status", "--porcelain") == ""  # .obs/ is excluded
    assert git(a, "log", "--format=%s").strip() == "Starter for the small run"
    solo_plan = plan_mod.load_plan(a / ".obs" / "plan.yaml")
    assert [t["name"] for t in solo_plan["tasks"]] == ["solo"]
    meta = json.loads((a / ".obs" / "eval.json").read_text())
    assert meta["cond"] == "A" and meta["suite_commit"] == suite.SUITE_COMMIT

    c = eval_setup.cmd_run("small", "C", 1, tmp_path)
    assert [t["name"] for t in plan_mod.load_plan(c / ".obs" / "plan.yaml")["tasks"]] == [
        "objects", "core"
    ]  # fmt: skip
    with pytest.raises(eval_setup.SetupError, match="already exists"):
        eval_setup.cmd_run("small", "C", 1, tmp_path)


def test_starter_examples_run_against_the_stub(tmp_path, monkeypatch):
    """The starter's runner works, and the stub fails every example."""
    repo = tmp_path / "r"
    eval_setup.make_repo(repo, "small")
    out = subprocess.run([sys.executable, "examples/run.py"], cwd=repo, capture_output=True,
                         text=True)  # fmt: skip
    assert out.returncode == 1 and "0/26 examples pass" in out.stdout


def test_freeze_refuses_to_replan(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_setup, "PLANS", tmp_path / "plans")
    (tmp_path / "plans").mkdir()
    (tmp_path / "plans" / "small.yaml").write_text("goal: x\n")
    src = tmp_path / "small-plan"
    eval_setup.make_repo(src, "small")
    from observatory import plan as plan_mod

    plan_mod.dump_plan({**PLAN, "tasks": PLAN["tasks"][1:]}, src / ".obs" / "plan.yaml")
    with pytest.raises(eval_setup.SetupError, match="already frozen"):
        eval_setup.cmd_freeze("small", tmp_path)


# timeline.py


def commit_at(repo: Path, branch: str, rel: str, text: str, when: int) -> None:
    git(repo, "checkout", "-q", branch)
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    git(repo, "add", "-A")
    date = f"@{when} +0000"
    env = {**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@x", "commit", "-q", "-m", rel],
        cwd=repo, env=env, check=True,
    )  # fmt: skip


@pytest.fixture
def run_repo(tmp_path):
    """A condition-C run: core and objects branches, objects conflicting at first."""
    from observatory import plan as plan_mod

    repo = tmp_path / "small-C1"
    repo.mkdir()
    (repo / "README.md").write_text("x\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "starter")
    for b in ("obs/core", "obs/objects"):
        git(repo, "branch", b)
    commit_at(repo, "obs/core", "core.py", "a\n", 1_000_100)
    commit_at(repo, "obs/objects", "core.py", "b\n", 1_000_200)  # conflicts with core
    commit_at(repo, "obs/objects", "objects.py", "o\n", 1_000_300)
    commit_at(repo, "obs/core", "more.py", "m\n", 1_000_400)
    git(repo, "checkout", "-q", "main")
    obs = repo / ".obs"
    plan_mod.dump_plan(PLAN, obs / "plan.yaml")
    events = [{"ts": "1970-01-12T13:46:40Z", "agent": "core", "event": "launched"},
              {"ts": "x", "agent": "core", "event": "relay_done"},
              {"ts": "x", "agent": "core", "event": "waiting"},
              {"ts": "x", "agent": "core", "event": "continue_paused"}]  # fmt: skip
    (obs / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    (obs / "eval.json").write_text(json.dumps({"size": "small", "cond": "C", "run": 1}))
    return repo


def fake_grade(checkout, size, suite_path=None, pin=True):
    """Score = share of the files core.py, more.py, objects.py present."""
    files = {p.name for p in Path(checkout).iterdir()}
    n = len(files & {"core.py", "more.py", "objects.py"})
    return {"score": round(100 * n / 3, 1), "passed": n, "total": 3}


def test_timeline_merges_branches_over_time(run_repo, monkeypatch):
    monkeypatch.setattr(timeline.grade, "grade", fake_grade)
    rows = timeline.build(run_repo, "small")
    assert [r["t"] for r in rows] == [100, 200, 300, 400]
    assert [r["branch"] for r in rows] == ["obs/core", "obs/objects", "obs/objects", "obs/core"]
    assert [r["passed"] for r in rows] == [1, 1, 1, 2]
    assert [r["merged"] for r in rows] == [1, 1, 1, 1]
    assert all(r["conflicts"] for r in rows[1:])  # objects conflicts with core.py
    assert git(run_repo, "status", "--porcelain", "--", ".", ":!.obs") == ""  # untouched


def test_timeline_scores_integration_commits(run_repo, monkeypatch):
    monkeypatch.setattr(timeline.grade, "grade", fake_grade)
    git(run_repo, "branch", "obs/integration", "obs/core")
    git(run_repo, "checkout", "-q", "obs/integration")
    git(run_repo, "merge", "-q", "obs/objects", "-X", "ours", "-m", "merge")
    commit_at(run_repo, "obs/integration", "fix.py", "f\n", 1_000_900)
    rows = timeline.build(run_repo, "small")
    assert rows[-1]["branch"] == "obs/integration" and rows[-1]["passed"] == 3
    assert rows[-1]["t"] == 900
    assert len(rows) == 5  # the fix only: setup's merge commits are partial states


def test_chart_draws_one_line_per_run(tmp_path):
    for size, cond, wall, points in [("small", "A", 1.5, [(30, 90.0), (90, 99.4)]),
                                     ("small", "C", 0.7, [(40, 99.4)]),
                                     ("big", "A", 20.3, [(600, 50.0)])]:  # fmt: skip
        d = tmp_path / size / f"{cond}-1"
        d.mkdir(parents=True)
        (d / "summary.json").write_text(json.dumps(
            {"size": size, "cond": cond, "run": 1, "wall_min": wall}))
        rows = "".join(f"{t},0,obs/x,abc,{s},1,2,1,\n" for t, s in points)
        (d / "timeline.csv").write_text(
            "t,at,branch,commit,score,passed,total,merged,conflicts\n" + rows)
    out = tmp_path / "chart.svg"
    assert chart.main(["--docs", str(tmp_path), "--out", str(out)]) == 0
    svg = out.read_text()
    assert svg.startswith("<svg") and svg.count("<path") == 3
    assert svg.count("<circle") == 4
    assert "A 99.4% · 1.5 min" in svg and "real jq 1.7.1" in svg


def test_chart_splits_panels_by_window(tmp_path):
    for cond, run, window in [("A", 1, None), ("A", 2, "200k")]:
        d = tmp_path / "big" / f"{cond}-{run}"
        d.mkdir(parents=True)
        s = {"size": "big", "cond": cond, "run": run, "wall_min": 9.0}
        if window:
            s["window"] = window
        (d / "summary.json").write_text(json.dumps(s))
        (d / "timeline.csv").write_text(
            "t,at,branch,commit,score,passed,total,merged,conflicts\n60,0,obs/x,abc,50,1,2,1,\n")
    svg = chart.render(chart.load(tmp_path))
    assert "jq clone, 1M window" in svg and "jq clone, 200k window" in svg
    assert svg.index("1M window") < svg.index("200k window")


# report.py


def test_report_summarizes_and_tabulates(run_repo, tmp_path, monkeypatch):
    monkeypatch.setattr(timeline.grade, "grade", fake_grade)
    monkeypatch.setattr(report, "PLANS", tmp_path / "noplans")
    base = usage.encode(run_repo)
    projects = tmp_path / "projects"
    transcript(projects / f"{base}-obs-core" / "a.jsonl", [call("m1", cr=150_000)])
    transcript(projects / f"{base}-obs-objects" / "a.jsonl", [call("m2", cr=90_000)])
    monkeypatch.setattr(usage, "PROJECTS", projects)
    monkeypatch.setattr(usage.run_usage, "__defaults__", (projects,))
    docs = tmp_path / "docs"

    s = report.report(run_repo, docs)
    assert s["wall_min"] == round(400 / 60, 1) and s["final_score"] == 66.7
    assert s["t50_min"] == round(400 / 60, 1) and s["t95_min"] is None
    assert s["peak_context_by_agent"] == {"core": 150_101, "objects": 90_101}
    assert s["relays"] == 1 and s["interventions"] == 2 and s["claude_versions"] == []
    assert s["intervention_counts"]["permission prompts"] == 1
    out = docs / "small" / "C-1"
    assert {p.name for p in out.iterdir()} >= {"summary.json", "timeline.csv", "events.jsonl",
                                                "plan.yaml", "usage.json", "status"}  # fmt: skip
    table = (docs / "results.md").read_text()
    assert "| small | C | 1 | 2 | 1M | 6.7 | 66.7 |" in table
    assert "small,C,1,2" in (docs / "results.csv").read_text()


# jqsuite.py and runner_jq.py (the big run)

import jqsuite  # noqa: E402

JQ_TEST = """# comment
.
{"a":1}
{"a":1}

.[]
[1,2]
1
2

%%FAIL
{
jq: error: syntax error

%%FAIL IGNORE MSG
}
whatever

  # indented comment
input
null
1

[.[]|tojson]
[nan]
["null"]
"""

FAKE_JQ = '''
class JqError(Exception):
    pass


class Program:
    def __init__(self, text):
        self.text = text

    def run(self, value):
        if self.text == ".":
            yield value
        elif self.text == ".[]":
            yield from value
        elif self.text == "1, error":
            yield 1
            raise JqError("boom")
        elif self.text == "1, 2":
            yield 1
            yield 2
        elif self.text == "loop":
            while True:
                pass


def compile(text):
    if text in ("{", "}"):
        raise JqError("syntax error")
    return Program(text)
'''


def test_jq_parse_and_exclusions():
    tests = jqsuite.parse(JQ_TEST, "jq")
    assert [t["program"] for t in tests] == [".", ".[]", "{", "}", "input", "[.[]|tojson]"]
    assert tests[1]["outputs"] == ["1", "2"] and tests[1]["input"] == "[1,2]"
    assert tests[2] == {"file": "jq", "line": 12, "program": "{", "fail": True}
    kept = [t["program"] for t in tests if jqsuite.gradable(t)]
    assert kept == [".", ".[]", "{", "}"]  # input needs more inputs; nan is not JSON


def jq_case(program, given="null", outputs=(), fail=False):
    if fail:
        return {"file": "jq", "program": program, "fail": True}
    return {"file": "jq", "program": program, "input": given, "outputs": list(outputs)}


def test_runner_jq_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("OBS_EVAL_PER_TEST", "1")
    co = tmp_path / "co"
    (co / "jqlite").mkdir(parents=True)
    (co / "jqlite" / "__init__.py").write_text(FAKE_JQ)
    cases = [
        jq_case(".", '{"a":1,"b":[1.0,true]}', ['{"b":[1,true],"a":1}']),  # JSON equality
        jq_case(".", "[1]", ["[true]"]),  # 1 is not true
        jq_case(".[]", "[1,2]", ["1", "2"]),
        jq_case(".[]", "[1,2]", ["1"]),  # a superfluous output fails
        jq_case(".[]", "[1]", ["1", "2"]),  # too few outputs fails
        jq_case("1, error", "null", ["1"]),  # an error after the last output passes
        jq_case("1, error", "null", ["1", "2"]),  # an error before it fails
        jq_case("{", fail=True),  # compile error expected and raised
        jq_case(".", fail=True),  # compiled, but should not have
        jq_case("loop", "null", ["1"]),  # times out
        jq_case("1, 2", "null", ["1", "2"]),
    ]
    results, error = grade.run_tests(co, cases, grade.RUNNERS["big"])
    assert error is None
    assert results == [True, False, True, False, False, True, False, True, False, False, True]


def test_big_starter_examples_fail_on_the_stub(tmp_path):
    repo = tmp_path / "big"
    eval_setup.make_repo(repo, "big")
    assert (repo / "jqlite" / "__init__.py").exists()
    assert "$keywords" not in (repo / "README.md").read_text()
    out = subprocess.run([sys.executable, "examples/run.py"], cwd=repo, capture_output=True,
                         text=True)  # fmt: skip
    assert out.returncode == 1 and "3/49 examples pass" in out.stdout  # the compile-error ones
