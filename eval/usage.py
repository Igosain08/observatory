"""Add up token usage for a run from Claude Code's transcripts.

    uv run python eval/usage.py RUN_REPO [--json OUT]

Claude Code writes every API response's usage into
~/.claude/projects/<cwd with non-alphanumerics as dashes>/*.jsonl, and starts a new
file after each /clear. A run's sessions are those whose folder is the run repo or
one of its worktrees (<repo>-obs-<name>). Each response is counted once (by message
id), subagent transcripts included.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "projects"

# US dollars per million tokens: (input, cache write 5 min, cache read, output).
# Opus 5.5, Sonnet 5.5 and Haiku 5.5 from the claude-api skill's model table (cached
# 2026-11-03); a 5-minute cache write is 1.25x the input price.
PRICES_CHECKED = "2026-11-03"
PRICES = {
    "opus": (4.00, 5.00, 0.20, 20.00),
    "sonnet": (2.00, 2.50, 0.10, 10.00),
    "haiku": (0.10, 0.125, 0.01, 0.50),
}
FIELDS = ("input", "cache_write", "cache_read", "output")


def encode(path: Path | str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def run_dirs(repo: Path, projects: Path = PROJECTS) -> list[Path]:
    """Transcript folders of the run repo and its worktrees."""
    names = {encode(repo), encode(Path(repo).resolve())}
    found = []
    if not projects.is_dir():
        return found
    for d in sorted(projects.iterdir()):
        if d.is_dir() and any(d.name == n or d.name.startswith(n + "-obs-") for n in names):
            found.append(d)
    return found


def family(model: str | None) -> str:
    m = (model or "").lower()
    return next((f for f in PRICES if f in m), "unknown")


def read_dir(d: Path) -> dict:
    """Usage in one transcript folder."""
    calls: dict[str, dict] = {}
    compactions: set[str] = set()
    sessions: set[str] = set()
    versions: set[str] = set()
    first = last = None
    for f in sorted(d.rglob("*.jsonl")):
        for line in f.open(encoding="utf-8", errors="replace"):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("version"), str):
                versions.add(rec["version"])
            if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
                compactions.add(rec.get("uuid") or line)
            msg = rec.get("message")
            if rec.get("type") != "assistant" or not isinstance(msg, dict):
                continue
            u = msg.get("usage")
            mid = msg.get("id")
            if not isinstance(u, dict) or not mid:
                continue
            if rec.get("sessionId"):
                sessions.add(rec["sessionId"])
            t = rec.get("timestamp")
            if t:
                first = t if first is None or t < first else first
                last = t if last is None or t > last else last
            row = {
                "model": msg.get("model"),
                "input": u.get("input_tokens") or 0,
                "cache_write": u.get("cache_creation_input_tokens") or 0,
                "cache_read": u.get("cache_read_input_tokens") or 0,
                "output": u.get("output_tokens") or 0,
                "sidechain": bool(rec.get("isSidechain")),
            }
            old = calls.get(mid)
            if old is None or row["output"] >= old["output"]:  # streamed: keep the last
                calls[mid] = row
    by_model: dict[str, dict] = defaultdict(lambda: {"calls": 0, **dict.fromkeys(FIELDS, 0)})
    peak = 0
    for c in calls.values():
        m = by_model[c["model"] or "unknown"]
        m["calls"] += 1
        for k in FIELDS:
            m[k] += c[k]
        if not c["sidechain"]:
            peak = max(peak, c["input"] + c["cache_write"] + c["cache_read"])
    return {
        "dir": d.name,
        "by_model": dict(by_model),
        "calls": len(calls),
        "sessions": len(sessions),
        "compactions": len(compactions),
        "peak_context": peak,
        "versions": sorted(versions),
        "first": first,
        "last": last,
    }


def cost(by_model: dict[str, dict]) -> float | None:
    total = 0.0
    for model, m in by_model.items():
        p = PRICES.get(family(model))
        if p is None:
            return None
        total += sum(m[k] * price for k, price in zip(FIELDS, p, strict=True)) / 1e6
    return round(total, 2)


def merge(parts: list[dict]) -> dict:
    by_model: dict[str, dict] = defaultdict(lambda: {"calls": 0, **dict.fromkeys(FIELDS, 0)})
    for p in parts:
        for model, m in p["by_model"].items():
            for k, v in m.items():
                by_model[model][k] += v
    by_model = dict(by_model)
    totals = {k: sum(m[k] for m in by_model.values()) for k in ("calls", *FIELDS)}
    return {
        "by_model": by_model,
        **totals,
        "tokens": sum(totals[k] for k in FIELDS),
        "cost_usd": cost(by_model),
        "prices_checked": PRICES_CHECKED,
    }


def run_usage(repo: Path, projects: Path = PROJECTS) -> dict:
    dirs = [read_dir(d) for d in run_dirs(repo, projects)]
    return {**merge(dirs), "dirs": dirs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)
    u = run_usage(args.repo.expanduser())
    for d in u["dirs"]:
        print(f"{d['dir']}: {d['calls']} calls, {d['sessions']} sessions, "
              f"peak context {d['peak_context']:,}, {d['compactions']} compactions")
    print(f"total: {u['calls']} calls, {u['tokens']:,} tokens, ${u['cost_usd']}")
    if args.json:
        args.json.write_text(json.dumps(u, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
