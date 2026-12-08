"""Run the hidden jq tests against one checkout. Started by grade.py in its own process.

Usage: python -I runner_jq.py CHECKOUT CASES_JSON RESULTS_JSON

Imports `jqlite` from CHECKOUT. For each test, `jqlite.compile(program)` must raise
for a `%%FAIL` test; otherwise `compile(program).run(input)` must yield the expected
outputs in order (compared as JSON values) and nothing more. As in jq's harness, an
error after the last expected output still passes. A test fails if it raises
earlier, or takes longer than PER_TEST seconds. Results go to a file, not stdout.
"""

import json
import math
import os
import signal
import sys

PER_TEST = int(os.environ.get("OBS_EVAL_PER_TEST", "5"))  # seconds


class Timeout(BaseException):
    pass


def _alarm(signum, frame):
    raise Timeout


def json_equal(a, b) -> bool:
    """jq's equality: 1 == 1.0, but true is not 1; objects ignore key order."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a == b:
            return True
        try:
            fa, fb = float(a), float(b)
        except OverflowError:
            return False
        return fa == fb or (math.isnan(fa) and math.isnan(fb))
    if isinstance(a, str) or isinstance(b, str):
        return type(a) is type(b) and a == b
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    return False


def check(jqlite, t) -> bool:
    if t.get("fail"):
        try:
            jqlite.compile(t["program"])
        except Timeout:
            raise
        except BaseException:  # noqa: BLE001
            return True
        return False
    outputs = iter(jqlite.compile(t["program"]).run(json.loads(t["input"])))
    for line in t["outputs"]:
        try:
            got = next(outputs)
        except Timeout:
            raise
        except BaseException:  # noqa: BLE001  StopIteration, jq errors...
            return False
        if not json_equal(json.loads(line), got):
            return False
    try:
        next(outputs)
    except Timeout:
        raise
    except BaseException:  # noqa: BLE001
        return True
    return False


def main(checkout: str, cases_path: str, out_path: str) -> None:
    with open(cases_path, encoding="utf-8") as f:
        tests = json.load(f)
    results = [False] * len(tests)

    def save():
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(results, f)

    save()
    sys.path.insert(0, checkout)
    sys.setrecursionlimit(20_000)
    try:
        import jqlite
    except BaseException as e:  # noqa: BLE001
        print(f"import failed: {type(e).__name__}: {e}", file=sys.stderr)
        return
    signal.signal(signal.SIGALRM, _alarm)
    for i, t in enumerate(tests):
        signal.alarm(PER_TEST)
        try:
            results[i] = check(jqlite, t) is True
        except BaseException:  # noqa: BLE001
            results[i] = False
        finally:
            signal.alarm(0)
        if i % 50 == 0:
            save()
    save()


if __name__ == "__main__":
    os.environ["TZ"] = "UTC"
    if hasattr(__import__("time"), "tzset"):
        __import__("time").tzset()
    main(*sys.argv[1:4])
