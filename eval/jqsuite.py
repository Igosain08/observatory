"""The hidden grading suite for the big run: jq's own tests.

jq's test files (tests/*.test in github.com/jqlang/jq) hold blocks of a program, an
input, and the expected outputs, one JSON value per line, separated by blank lines.
`%%FAIL` blocks hold a program that must fail to compile. The rules mirror jq's
harness (src/jq_test.c), with two documented differences (eval/PROTOCOL.md): a
`%%FAIL` test passes on any compile error, without matching jq's message, and the
tests below that need things a test harness cannot give are left out.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

JQ_URL = "https://github.com/jqlang/jq"
JQ_COMMIT = "23f17c33b99de21bf0391a44586dd79299f7f815"  # 2026-12-08, jq-1.8.2-93
JQ_DIR = Path(os.environ.get("OBS_EVAL_JQ", "~/projects/jq-suite"))
FILES = ["jq", "man", "onig", "manonig", "base64", "uri"]  # not optional.test

# Programs using these need modules on a library path, the environment, or more
# inputs than the one each test gives.
EXCLUDED_WORDS = ["import", "include", "modulemeta", "get_search_list", "env", "$ENV",
                  "input", "inputs", "input_filename", "$__prog_args"]  # fmt: skip
EXCLUDED = re.compile(
    r"(?<![\w$])(" + "|".join(re.escape(w) for w in EXCLUDED_WORDS) + r")(?![\w])"
)


class SuiteError(Exception):
    pass


def jq_dir(path: str | Path | None = None) -> Path:
    return Path(path or JQ_DIR).expanduser()


def check_pin(path: Path) -> str:
    if not (path / "tests" / "jq.test").is_file():
        raise SuiteError(f"{path} is not a clone of {JQ_URL}")
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True,
                         text=True, check=False)  # fmt: skip
    head = out.stdout.strip()
    if head != JQ_COMMIT:
        raise SuiteError(
            f"{path} is at {head or 'an unknown commit'}, not the pinned {JQ_COMMIT}; "
            f"run: git -C {path} checkout {JQ_COMMIT}"
        )
    return head


def _skip(line: str) -> bool:
    s = line.lstrip(" \t")
    return s == "" or s.startswith("#")


def parse(text: str, name: str) -> list[dict]:
    """Every test in one .test file, as jq's harness reads them."""
    lines = text.split("\n")
    tests: list[dict] = []
    i, must_fail = 0, False
    while i < len(lines):
        line = lines[i]
        i += 1
        if _skip(line):
            continue
        if line in ("%%FAIL", "%%FAIL IGNORE MSG"):
            must_fail = True
            continue
        start = i
        if must_fail:
            while i < len(lines) and not _skip(lines[i]):
                i += 1
            tests.append({"file": name, "line": start, "program": line, "fail": True})
            must_fail = False
            continue
        given = lines[i] if i < len(lines) else ""
        i += 1
        outputs = []
        while i < len(lines) and not _skip(lines[i]):
            outputs.append(lines[i])
            i += 1
        tests.append({"file": name, "line": start, "program": line, "input": given,
                      "outputs": outputs})  # fmt: skip
    return tests


def gradable(t: dict) -> bool:
    if EXCLUDED.search(t["program"]):
        return False
    if t.get("fail"):
        return True
    try:
        for s in (t["input"], *t["outputs"]):
            json.loads(s)
    except ValueError:
        return False
    return True


def load_cases(path: Path) -> list[dict]:
    tests = []
    for name in FILES:
        f = path / "tests" / f"{name}.test"
        try:
            text = f.read_text()
        except OSError as e:
            raise SuiteError(f"cannot read {f}: {e}") from None
        tests += [t for t in parse(text, name) if gradable(t)]
    return tests
