"""The hidden grading suite: where it is, which commit, and which cases each size grades.

The suite is the official JSON-Schema-Test-Suite, cloned outside every repo the agents
can see. Grading uses its `validation/tests/*.json` files (not `optional/`), keeps the
cases compatible with draft 2020-12, and then keeps only the cases whose schemas use
nothing but the size's keywords.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

SUITE_URL = "https://github.com/json-schema-org/JSON-Schema-Test-Suite"
SUITE_COMMIT = "e2a68a15cd490750fd6b95e604e4054d7d978d1f"  # 2026-11-16
SUITE_DIR = Path(os.environ.get("OBS_EVAL_SUITE", "~/projects/JSON-Schema-Test-Suite"))
DIALECT = 2020

# Keywords that never change the result, so they may appear in any scope.
ANNOTATIONS = {"$schema", "$comment", "title", "description", "default", "examples",
               "deprecated", "readOnly", "writeOnly"}  # fmt: skip

SMALL = [
    "type", "enum", "const",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "pattern",
    "minItems", "maxItems", "uniqueItems",
    "minProperties", "maxProperties", "required",
]  # fmt: skip

# Each size: the suite files it grades and the keywords its schemas may use.
# The big size is chosen from the small run's context growth (eval/PROTOCOL.md).
SCOPES: dict[str, dict[str, list[str]]] = {
    "small": {
        "files": [
            "type", "enum", "const", "boolean_schema",
            "minimum", "maximum", "multipleOf",
            "minLength", "maxLength", "pattern",
            "minItems", "maxItems", "uniqueItems",
            "minProperties", "maxProperties", "required",
        ],  # fmt: skip
        "keywords": SMALL,
    },
}

# How each keyword holds subschemas, for walking a schema.
ONE_SCHEMA = {"not", "if", "then", "else", "items", "contains", "additionalProperties",
              "propertyNames", "unevaluatedItems", "unevaluatedProperties", "contentSchema",
              "additionalItems"}  # fmt: skip
SCHEMA_LIST = {"allOf", "anyOf", "oneOf", "prefixItems"}
SCHEMA_MAP = {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}


class SuiteError(Exception):
    pass


def suite_dir(path: str | Path | None = None) -> Path:
    return Path(path or SUITE_DIR).expanduser()


def check_pin(path: Path) -> str:
    """The suite's HEAD commit. Raises SuiteError if it is not the pinned one."""
    if not (path / "validation" / "tests").is_dir():
        raise SuiteError(f"{path} is not a JSON-Schema-Test-Suite clone ({SUITE_URL})")
    out = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True, check=False
    )
    head = out.stdout.strip()
    if head != SUITE_COMMIT:
        raise SuiteError(
            f"{path} is at {head or 'an unknown commit'}, not the pinned {SUITE_COMMIT}; "
            f"run: git -C {path} checkout {SUITE_COMMIT}"
        )
    return head


def compatible(compat: str | None, version: int = DIALECT) -> bool:
    """The suite README's compatibility rule (validation/README.md, "Compatibility matching")."""
    if not compat:
        return True
    ok = True
    for raw in str(compat).split(","):
        c = raw.strip()
        if c.startswith("<="):
            op, v = "<=", int(c[2:])
        elif c.startswith("="):
            op, v = "=", int(c[1:])
        else:
            op, v = "", int(c)
        ok = version >= v if op == "" else version <= v if op == "<=" else version == v
        if version <= v:
            break
    return ok


def keywords(schema: object) -> set[str]:
    """Every keyword used anywhere in a schema."""
    found: set[str] = set()
    stack = [schema]
    while stack:
        s = stack.pop()
        if not isinstance(s, dict):
            continue  # true, false, or not a schema
        for k, v in s.items():
            found.add(k)
            if k in ONE_SCHEMA:
                stack.append(v)
            elif k in SCHEMA_LIST and isinstance(v, list):
                stack.extend(v)
            elif k in SCHEMA_MAP and isinstance(v, dict):
                stack.extend(v.values())
    return found


def in_scope(case: dict, allowed: set[str]) -> bool:
    if not compatible(case.get("compatibility")):
        return False
    if case.get("tags") or case.get("externalSchemas"):
        return False
    schemas = [case.get("schema")]
    return all(keywords(s) <= allowed | ANNOTATIONS for s in schemas)


def load_cases(size: str, path: Path) -> list[dict]:
    """The graded tests for a size: one dict per test, with file, case and test names."""
    if size not in SCOPES:
        raise SuiteError(f"unknown size {size!r}; known: {', '.join(SCOPES)}")
    scope = SCOPES[size]
    allowed = set(scope["keywords"])
    tests = []
    for name in scope["files"]:
        f = path / "validation" / "tests" / f"{name}.json"
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError) as e:
            raise SuiteError(f"cannot read {f}: {e}") from None
        for case in data.get("tests", []):
            if not in_scope(case, allowed):
                continue
            for t in case["tests"]:
                tests.append({
                    "file": name,
                    "case": case["description"],
                    "test": t["description"],
                    "schema": case["schema"],
                    "data": t["data"],
                    "valid": t["valid"],
                })  # fmt: skip
    return tests
