"""Draw score against time for every run, as an SVG for the Pages site.

    uv run python eval/chart.py [--docs docs/eval] [--out docs/_includes/eval-chart.svg]

One panel per size, one step line per run (the score holds until the next
commit), colored by condition and labeled at its end. A dashed gray line marks the
size's reference point. Each commit is a dot with a hover title. Meant to be
inlined in the page with `{% include eval-chart.svg %}`.
"""

from __future__ import annotations

import argparse
import csv
import json
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent / "docs" / "eval"
OUT = HERE.parent / "docs" / "_includes" / "eval-chart.svg"

# Categorical slots 1 and 2 of the dataviz reference palette (validated, light).
COLORS = {"A": "#257de0", "C": "#f47230"}
LABELS = {"A": "A: one agent", "C": "C: Observatory"}
TEXT, TEXT2, GRID, AXIS = "#191919", "#666666", "#e8e8e8", "#bdbdbd"
DEFAULT_WINDOW = "1M"  # Claude Code's own, when a run did not set --autocompact
# Score of the empty starter, where every line begins, and the reference line.
STUB = {"small": 0.0, "big": 1.5}
REFERENCE = {"small": (50.3, "always “valid” 50.3%"), "big": (81.7, "real jq 1.7.1 81.7%")}
TITLES = {"small": "Small: JSON Schema validator (350 tests)",
          "big": "Big: jq clone (945 tests)"}  # fmt: skip

W, H = 400, 270  # one panel
LEFT, RIGHT, TOP, BOTTOM = 44, 132, 56, 40
FONT = "font-family=\"system-ui, -apple-system, 'Segoe UI', sans-serif\""


def load(docs: Path) -> dict[tuple[str, str], list[dict]]:
    """Runs grouped into panels by (size, auto-compact window)."""
    panels: dict[tuple[str, str], list[dict]] = {}
    for summary in sorted(docs.glob("*/*/summary.json")):
        s = json.loads(summary.read_text())
        with (summary.parent / "timeline.csv").open() as f:
            rows = list(csv.DictReader(f))
        points = [(int(r["t"]) / 60, float(r["score"]), r) for r in rows if r["t"]]
        key = (s["size"], s.get("window") or DEFAULT_WINDOW)
        panels.setdefault(key, []).append({"summary": s, "points": points})
    return panels


def window_bytes(w: str) -> float:
    """200k -> 200000, for ordering panels by window, largest first."""
    w = w.lower()
    scale = {"k": 1e3, "m": 1e6}.get(w[-1:], 1)
    try:
        return float(w.rstrip("km")) * scale
    except ValueError:
        return 0.0


def nice_max(x: float) -> float:
    for step in (1, 2, 5, 10, 15, 20, 30, 60, 90, 120, 180, 240):
        if x <= step:
            return step
    return x


def tick_step(xmax: float) -> float:
    """The smallest round step that puts at most 6 ticks on the axis."""
    for step in (0.25, 0.5, 1, 2, 5, 10, 15, 30, 60):
        if xmax / step <= 6:
            return step
    return xmax / 4


def panel(size: str, title: str, runs: list[dict], ox: float, oy: float) -> list[str]:
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM
    xmax = nice_max(max([p[0] for r in runs for p in r["points"]] + [0.5]))

    def X(m: float) -> float:
        return ox + LEFT + pw * m / xmax

    def Y(score: float) -> float:
        return oy + TOP + ph * (1 - score / 100)

    out = [f'<text x="{ox + LEFT}" y="{oy + 40}" fill="{TEXT}" font-size="13" '
           f'font-weight="600" {FONT}>{escape(title)}</text>']  # fmt: skip
    for v in (0, 25, 50, 75, 100):
        out.append(f'<line x1="{X(0)}" x2="{X(xmax)}" y1="{Y(v)}" y2="{Y(v)}" '
                   f'stroke="{GRID}" stroke-width="1"/>')  # fmt: skip
        out.append(f'<text x="{X(0) - 6}" y="{Y(v) + 4}" text-anchor="end" fill="{TEXT2}" '
                   f'font-size="11" {FONT}>{v}%</text>')  # fmt: skip
    step = tick_step(xmax)
    for i in range(int(xmax / step + 1e-9) + 1):
        m = step * i
        label = f"{m:g}"
        out.append(f'<text x="{X(m)}" y="{oy + TOP + ph + 16}" text-anchor="middle" fill="{TEXT2}" '
                   f'font-size="11" {FONT}>{label}</text>')  # fmt: skip
    out.append(f'<line x1="{X(0)}" x2="{X(xmax)}" y1="{Y(0)}" y2="{Y(0)}" stroke="{AXIS}"/>')
    out.append(f'<text x="{X(xmax / 2)}" y="{oy + TOP + ph + 32}" text-anchor="middle" '
               f'fill="{TEXT2}" font-size="11" {FONT}>minutes since launch</text>')  # fmt: skip
    ref, ref_label = REFERENCE.get(size, (None, ""))
    if ref is not None:
        out.append(f'<line x1="{X(0)}" x2="{X(xmax)}" y1="{Y(ref)}" y2="{Y(ref)}" '
                   f'stroke="#9c9c9c" stroke-width="1" stroke-dasharray="4 3"/>')  # fmt: skip
    labels = []
    if ref is not None:  # labeled in the margin with the runs, so nothing collides
        labels.append([Y(ref), Y(ref), None, ref_label, xmax, "#9c9c9c"])
    latest: dict[str, int] = {}
    count: dict[str, int] = {}
    for r in runs:
        c = r["summary"]["cond"]
        latest[c] = max(latest.get(c, 0), r["summary"].get("run") or 0)
        count[c] = count.get(c, 0) + 1
    for r in runs:
        s, pts = r["summary"], r["points"]
        color = COLORS.get(s["cond"], TEXT2)
        # Several runs of one setup in a panel: name each by run, and draw the
        # earlier ones dashed and faded so the latest reads as the comparison.
        several = count[s["cond"]] > 1
        earlier = several and (s.get("run") or 0) < latest[s["cond"]]
        style = ' stroke-dasharray="5 4" opacity="0.55"' if earlier else ""
        x0, y0 = 0.0, STUB.get(size, 0.0)
        d = [f"M{X(x0):.1f},{Y(y0):.1f}"]
        for m, score, _ in pts:
            d.append(f"H{X(m):.1f}V{Y(score):.1f}")
        out.append(f'<path d="{"".join(d)}" fill="none" stroke="{color}" stroke-width="2" '
                   f'stroke-linejoin="round"{style}/>')  # fmt: skip
        for m, score, row in pts:
            tip = (f"{LABELS.get(s['cond'], s['cond'])}, run {s.get('run')}, {m:.1f} min: {score}% "
                   f"({row['passed']}/{row['total']}), commit on {row['branch']}")  # fmt: skip
            out.append(f'<circle cx="{X(m):.1f}" cy="{Y(score):.1f}" r="4" fill="{color}" '
                       f'stroke="#ffffff" stroke-width="2"{style}><title>{escape(tip)}</title>'
                       f'</circle>')  # fmt: skip
        if pts:
            m, score, _ = pts[-1]
            name = LABELS.get(s["cond"], s["cond"]).split(":")[0]
            if several:
                name += f"-{s.get('run')}"
            text = f"{name} {score:g}% · {s['wall_min']:g} min"
            labels.append([Y(score), Y(score), s, text, m, color])
    # End labels sit in the right margin, stacked so they never overlap, with a
    # thin leader back to the line's final height.
    labels.sort(key=lambda v: v[0])
    for i in range(1, len(labels)):
        labels[i][0] = max(labels[i][0], labels[i - 1][0] + 15)
    for y, y_line, s, text, m, color in labels:
        lx = X(xmax) + 6
        if s is not None:
            out.append(f'<line x1="{X(m):.1f}" x2="{lx - 2:.1f}" y1="{y_line:.1f}" '
                       f'y2="{y_line:.1f}" stroke="{color}" stroke-width="1" '
                       f'stroke-dasharray="1 3"/>')  # fmt: skip
        ink, size = (TEXT, 11) if s is not None else (TEXT2, 10)
        out.append(f'<text x="{lx:.1f}" y="{y + 4:.1f}" fill="{ink}" font-size="{size}" '
                   f"{FONT}>{escape(text)}</text>")  # fmt: skip
    return out


def render(panels: dict[tuple[str, str], list[dict]]) -> str:
    rank = {"small": 0, "big": 1}
    order = sorted(panels, key=lambda k: (rank.get(k[0], 2), k[0], -window_bytes(k[1])))
    windows: dict[str, set[str]] = {}
    for size, w in order:
        windows.setdefault(size, set()).add(w)
    cols = min(len(order), 2) or 1  # two panels a row keeps the text readable
    width = W * cols
    height = H * max(1, -(-len(order) // cols))
    body = []
    lx = LEFT
    for cond in ("A", "C"):  # legend, one row above the panels
        body.append(f'<line x1="{lx}" x2="{lx + 18}" y1="12" y2="12" '
                    f'stroke="{COLORS[cond]}" stroke-width="2"/>')  # fmt: skip
        body.append(f'<text x="{lx + 24}" y="16" fill="{TEXT}" font-size="11" {FONT}>'
                    f"{escape(LABELS[cond])}</text>")  # fmt: skip
        lx += 150
    for i, (size, w) in enumerate(order):
        title = TITLES.get(size, size)
        if len(windows[size]) > 1:  # name the window when a size was run with several
            title = title.replace(" (", f", {w} window (", 1)
        body += panel(size, title, panels[(size, w)], (i % cols) * W, (i // cols) * H)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="Hidden-test score against minutes since launch, '
        f'per run" style="max-width:100%;height:auto;background:#ffffff">\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--docs", type=Path, default=DOCS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    svg = render(load(args.docs))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(svg)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
