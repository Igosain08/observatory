"""Run the example cases in examples/cases.json against jqlite.

    python3 examples/run.py

Exits 1 if any example fails.
"""

import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import jqlite  # noqa: E402


def same(a, b):
    """JSON equality: 1 == 1.0, but true is not 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b or (
        isinstance(a, (int, float)) and isinstance(b, (int, float)) and a == b
    )


def check(case):
    """None if the case passes, else a description of what went wrong."""
    try:
        program = jqlite.compile(case["program"])
    except Exception as e:  # noqa: BLE001
        if case.get("compile_error"):
            return None
        return f"did not compile: {type(e).__name__}: {e}"
    if case.get("compile_error"):
        return "compiled, but should fail to compile"
    want = case["outputs"]
    try:
        got = list(itertools.islice(program.run(case["input"]), len(want) + 1))
    except Exception as e:  # noqa: BLE001
        return f"raised {type(e).__name__}: {e}"
    if not same(got, want):
        return f"expected {json.dumps(want)}, got {got!r}"
    return None


def main() -> int:
    cases = json.loads((ROOT / "examples" / "cases.json").read_text())
    failed = 0
    for case in cases:
        problem = check(case)
        if problem:
            failed += 1
            print(f"FAIL {case['program']}: {problem}")
    print(f"{len(cases) - failed}/{len(cases)} examples pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
