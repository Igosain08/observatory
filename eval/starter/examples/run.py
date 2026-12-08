"""Run the example cases in examples/cases.json against jsonschema_lite.validate.

    python3 examples/run.py

Exits 1 if any example fails.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jsonschema_lite import validate  # noqa: E402


def main() -> int:
    cases = json.loads((ROOT / "examples" / "cases.json").read_text())
    failed = total = 0
    for case in cases:
        for t in case["tests"]:
            total += 1
            try:
                got = validate(t["data"], case["schema"])
            except Exception as e:  # noqa: BLE001
                got = f"{type(e).__name__}: {e}"
            if got is not t["valid"]:
                failed += 1
                print(f"FAIL {case['description']} / {t['description']}: "
                      f"expected {t['valid']}, got {got}")
    print(f"{total - failed}/{total} examples pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
