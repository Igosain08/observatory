"""Score a checkout of the validator against the hidden suite.

    uv run python eval/grade.py CHECKOUT --size small [--suite DIR] [--json OUT]

The score is the share of the size's tests passed (eval/suite.py says which tests).
The checkout's code runs in a separate, isolated Python process (eval/runner.py).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import suite  # noqa: E402

RUNNER = HERE / "runner.py"
TOTAL_TIMEOUT = 600


def grade(checkout: Path, size: str, suite_path: Path | None = None, pin: bool = True) -> dict:
    path = suite.suite_dir(suite_path)
    commit = suite.check_pin(path) if pin else None
    tests = suite.load_cases(size, path)
    results, error = run_tests(Path(checkout), tests)
    by_file: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t, ok in zip(tests, results, strict=True):
        by_file[t["file"]][0] += ok
        by_file[t["file"]][1] += 1
    passed = sum(results)
    return {
        "size": size,
        "passed": passed,
        "total": len(tests),
        "score": round(100 * passed / len(tests), 1) if tests else 0.0,
        "by_file": dict(by_file),
        "suite_commit": commit,
        "error": error,
    }


def run_tests(checkout: Path, tests: list[dict]) -> tuple[list[bool], str | None]:
    """Run the tests in a fresh `python -I`. Returns (passed per test, error or None)."""
    with tempfile.TemporaryDirectory(prefix="obs-grade-") as tmp:
        cases = Path(tmp) / "cases.json"
        out = Path(tmp) / "results.json"
        cases.write_text(json.dumps(tests))
        cmd = [sys.executable, "-I", str(RUNNER), str(checkout.resolve()), str(cases), str(out)]
        error = None
        try:
            proc = subprocess.run(
                cmd, cwd=tmp, capture_output=True, text=True, timeout=TOTAL_TIMEOUT,
                stdin=subprocess.DEVNULL,
            )  # fmt: skip
            if proc.returncode != 0:
                error = f"runner exited {proc.returncode}: {proc.stderr.strip()[-500:]}"
            elif proc.stderr.strip().startswith("import failed"):
                error = proc.stderr.strip()[-500:]
        except subprocess.TimeoutExpired:
            error = f"timed out after {TOTAL_TIMEOUT} s"
        try:
            results = json.loads(out.read_text())
        except (OSError, ValueError):
            results = [False] * len(tests)
            error = error or "runner wrote no results"
    if len(results) != len(tests):
        return [False] * len(tests), error or "wrong number of results"
    return [r is True for r in results], error


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("checkout", type=Path)
    ap.add_argument("--size", required=True, choices=sorted(suite.SCOPES))
    ap.add_argument("--suite", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None, help="Also write the result here.")
    args = ap.parse_args(argv)
    try:
        result = grade(args.checkout, args.size, args.suite)
    except suite.SuiteError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for name, (p, t) in sorted(result["by_file"].items()):
        print(f"{name:20} {p:4}/{t}")
    print(f"score {result['score']}% ({result['passed']}/{result['total']})")
    if result["error"]:
        print(f"error: {result['error']}")
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
