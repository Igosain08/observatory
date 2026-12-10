"""Collect one run's data into docs/eval/ and rebuild the results table.

    uv run python eval/report.py RUN_REPO [--docs docs/eval]

Writes docs/eval/<size>/<cond>-<run>/ (summary.json, timeline.csv, usage.json,
events.jsonl, plan.yaml, eval.json, status/<agent>.md), then rebuilds
docs/eval/results.md and results.csv from every summary.json there.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import timeline  # noqa: E402
import usage  # noqa: E402
from observatory import paths  # noqa: E402
from observatory import plan as plan_mod  # noqa: E402

DOCS = HERE.parent / "docs" / "eval"
PLANS = HERE / "plans"
MILESTONES = (50, 80, 95)
INTERVENTIONS = {
    "continue_paused": "user prompts",
    "waiting": "permission prompts",
    "stalled": "stalls",
    "relay_failed": "failed relays",
}
# Claude Code 2.1.304's own auto-compact window for these agents (docs/platform-notes.md).
DEFAULT_WINDOW = "1M"

TABLE = [
    ("size", "Size"), ("cond", "Cond"), ("run", "Run"), ("agents", "Agents"),
    ("window", "Window"), ("wall_min", "Wall (min)"), ("final_score", "Final score %"),
    ("t50_min", "50% at (min)"), ("t80_min", "80% at"), ("t95_min", "95% at"),
    ("tokens", "Tokens"), ("cost_usd", "Cost $"), ("peak_context", "Peak ctx"),
    ("relays", "Relays"), ("compactions", "Compactions"), ("interventions", "Interventions"),
]  # fmt: skip


def read_events(repo: Path) -> list[dict]:
    try:
        lines = (paths.obs_dir(repo) / "events.jsonl").read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def minutes(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds / 60, 1)


def agent_of(dir_name: str, repo: Path) -> str:
    """The agent a transcript folder belongs to: the part after -obs-, or 'root'."""
    marker = "-obs-"
    base = usage.encode(repo)
    rest = dir_name[len(base):] if dir_name.startswith(base) else dir_name
    return rest[len(marker):] if rest.startswith(marker) else "root"


def summarize(repo: Path, rows: list[dict], use: dict, events: list[dict], meta: dict) -> dict:
    plan = plan_mod.load_plan(paths.obs_dir(repo) / "plan.yaml")
    start = timeline.start_time(repo)
    end = rows[-1]["at"] if rows else None
    reached = {}
    for m in MILESTONES:
        hit = next((r for r in rows if r["score"] >= m), None)
        reached[f"t{m}_min"] = minutes(hit["at"] - start) if hit and start else None
    counts = {label: sum(e.get("event") == ev for e in events)
              for ev, label in INTERVENTIONS.items()}  # fmt: skip
    peaks = {agent_of(d["dir"], repo): d["peak_context"] for d in use["dirs"]}
    planner_file = PLANS / f"{meta['size']}-planner-usage.json"
    planner = json.loads(planner_file.read_text()) if planner_file.exists() else None
    cost = use["cost_usd"]
    if cost is not None and planner and planner.get("cost_usd") is not None:
        cost_all = round(cost + planner["cost_usd"], 2)
    else:
        cost_all = None
    return {
        "size": meta["size"],
        "cond": meta["cond"],
        "run": meta.get("run"),
        "agents": len(plan["tasks"]),
        "window": window(meta),
        "claude_versions": sorted({v for d in use["dirs"] if d["dir"] != usage.encode(repo)
                                   for v in d.get("versions", [])}),  # the agents' sessions
        "start": start,
        "end": end,
        "wall_min": minutes(end - start) if end and start else None,
        "final_score": rows[-1]["score"] if rows else 0.0,
        "final_passed": rows[-1]["passed"] if rows else 0,
        "final_total": rows[-1]["total"] if rows else None,
        "final_conflicts": rows[-1]["conflicts"] if rows else "",
        "commits": len(rows),
        **reached,
        "tokens": use["tokens"],
        "calls": use["calls"],
        "cost_usd": cost,
        "cost_with_planner_usd": cost_all,
        "peak_context": max(peaks.values(), default=0),
        "peak_context_by_agent": peaks,
        "relays": sum(e.get("event") == "relay_done" for e in events),
        "relay_reasons": [e.get("reason") for e in events if e.get("event") == "relay_start"],
        "compactions": sum(d["compactions"] for d in use["dirs"]),
        "continues": sum(e.get("event") == "continue" for e in events),
        "interventions": sum(counts.values()),
        "intervention_counts": counts,
    }


def save_run(repo: Path, docs: Path, rows: list[dict], use: dict, summary: dict) -> Path:
    out = docs / summary["size"] / f"{summary['cond']}-{summary['run']}"
    out.mkdir(parents=True, exist_ok=True)
    timeline.write_csv(rows, out / "timeline.csv")
    (out / "usage.json").write_text(json.dumps(use, indent=1) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    obs = paths.obs_dir(repo)
    for name in ("events.jsonl", "plan.yaml", "eval.json"):
        if (obs / name).exists():
            shutil.copyfile(obs / name, out / name)
    plan = plan_mod.load_plan(obs / "plan.yaml")
    status = out / "status"
    status.mkdir(exist_ok=True)
    for t in plan["tasks"]:
        f = paths.worktree_path(repo, t["name"]) / ".work" / "STATUS.md"
        if f.exists():
            shutil.copyfile(f, status / f"{t['name']}.md")
    return out


def window(meta: dict) -> str:
    """The agents' auto-compact window: --autocompact, or Claude Code's default."""
    return meta.get("autocompact") or DEFAULT_WINDOW


def cell(v: object) -> str:
    if v is None:
        return "-"
    if isinstance(v, int) and abs(v) >= 10_000:
        return f"{v:,}"
    return str(v)


def rebuild_table(docs: Path) -> list[dict]:
    summaries = [json.loads(p.read_text()) for p in sorted(docs.glob("*/*/summary.json"))]
    for s in summaries:
        s.setdefault("window", DEFAULT_WINDOW)  # runs reported before the column existed
    summaries.sort(key=lambda s: (s["size"] != "small", s["size"], s["run"] or 0, s["cond"]))
    with (docs / "results.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[k for k, _ in TABLE], extrasaction="ignore")
        w.writeheader()
        w.writerows(summaries)
    lines = [
        "# Comparison results",
        "",
        "One row per run, never averaged. Built by `eval/report.py`; the rules are in",
        "[eval/PROTOCOL.md](../../eval/PROTOCOL.md). Cost is the agents' tokens at API",
        "prices and leaves out the planner's one-off cost (in each summary.json).",
        "",
        "| " + " | ".join(h for _, h in TABLE) + " |",
        "|" + "---|" * len(TABLE),
    ]
    for s in summaries:
        lines.append("| " + " | ".join(cell(s.get(k)) for k, _ in TABLE) + " |")
    (docs / "results.md").write_text("\n".join(lines) + "\n")
    return summaries


def report(repo: Path, docs: Path = DOCS, suite_path: Path | None = None) -> dict:
    meta = json.loads((paths.obs_dir(repo) / "eval.json").read_text())
    rows = timeline.build(repo, meta["size"], suite_path)
    use = usage.run_usage(repo)
    events = read_events(repo)
    summary = summarize(repo, rows, use, events, meta)
    save_run(repo, docs, rows, use, summary)
    rebuild_table(docs)
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--docs", type=Path, default=DOCS)
    ap.add_argument("--suite", type=Path, default=None)
    args = ap.parse_args(argv)
    s = report(args.repo.expanduser(), args.docs, args.suite)
    for k, label in TABLE:
        print(f"{label:16} {cell(s.get(k))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
