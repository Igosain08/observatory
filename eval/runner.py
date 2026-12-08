"""Run the hidden tests against one checkout. Started by grade.py in its own process.

Usage: python -I runner.py CHECKOUT CASES_JSON RESULTS_JSON

Imports `jsonschema_lite` from CHECKOUT, calls `validate(data, schema)` for every
test, and writes a list of true/false (passed or not) to RESULTS_JSON. A test that
raises, returns a non-bool, or takes longer than PER_TEST seconds fails. Results go
to a file, not stdout, so the checkout's own prints cannot corrupt them.
"""

import json
import os
import signal
import sys

PER_TEST = int(os.environ.get("OBS_EVAL_PER_TEST", "2"))  # seconds


class Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise Timeout


def main(checkout: str, cases_path: str, out_path: str) -> None:
    with open(cases_path, encoding="utf-8") as f:
        tests = json.load(f)
    results = [False] * len(tests)

    def save():
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(results, f)

    save()  # if the import crashes, every test has failed
    sys.path.insert(0, checkout)
    sys.setrecursionlimit(10_000)
    try:
        from jsonschema_lite import validate
    except BaseException as e:  # noqa: BLE001
        print(f"import failed: {type(e).__name__}: {e}", file=sys.stderr)
        return
    signal.signal(signal.SIGALRM, _alarm)
    for i, t in enumerate(tests):
        signal.alarm(PER_TEST)
        try:
            got = validate(t["data"], t["schema"])
            results[i] = isinstance(got, bool) and got == t["valid"]
        except BaseException:  # noqa: BLE001  Timeout, RecursionError, SystemExit...
            results[i] = False
        finally:
            signal.alarm(0)
        if i % 50 == 0:
            save()
    save()


if __name__ == "__main__":
    main(*sys.argv[1:4])
