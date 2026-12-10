# Comparison results

Does Observatory help? The same task went to **A**, one Sonnet agent working
through the whole plan alone with the relay off, and to **C**, Observatory with
three Sonnet agents and the default relay limits. The code was graded on hidden
tests the agents never saw. The hypotheses, stop rule and grading were fixed in
[eval/PROTOCOL.md](../../eval/PROTOCOL.md) before the first run, and every
departure from it is listed there under "Deviations". The write-up with a
score-over-time chart is on the
[project page](https://igosain08.github.io/observatory/#does-it-help).

## Verdict

| Hypothesis (pre-registered) | Small: JSON Schema, 350 tests | Big: jq clone, 945 tests | Big, 200k window (A-2 vs C-3) |
|---|---|---|---|
| H1 time: C reaches A's final score in at most 70% of A's time | holds (48%) | **fails**: C ended 4 tests below A, at 70.6% of A's time | **fails**: C ended 12 tests below A, at 92% of A's time |
| H2 quality: C within 5 points of A | holds (equal) | holds (−0.5) | holds (−1.3) |
| H3 price: C's tokens relative to A's | 1.78× | 1.03× | 1.53× |
| H4 size: C's time advantage larger on the big task | | **fails** (48% then 70.6%) | |
| **Observatory helps (H1 and H2)** | **yes** | **not shown** | **not shown** |

One run per setup and size, so each result is a single observation. In the first
big run the agents had a 1M-token window and nothing ran short. In the 200k run A
compacted once (at 168k) and C's relay fired once (at 165k); C had no compactions.

**C-2 failed** (1.5%) on an Observatory bug: Claude Code's notice that a
backgrounded command had ended looked like a typed prompt, so `obs watch` paused
an agent's continue prompts. It is kept here as it was; the probe was fixed and C
was run again as C-3. See "Deviations" in PROTOCOL.md.

## Files

- [results.md](results.md) and [results.csv](results.csv): one row per run, built
  by `eval/report.py`.
- One folder per run, `<size>/<cond>-<run>/`:
  - `summary.json`: the numbers in the table, plus planner cost and versions
  - `timeline.csv`: hidden-test score after every commit (C: branches merged)
  - `usage.json`: tokens and cost per agent, from the Claude Code transcripts
  - `events.jsonl`: every Observatory event (launch, continue, relay)
  - `plan.yaml`, `eval.json` and `status/`: the plan, run settings and each
    agent's final `STATUS.md`
- The frozen plans are in [eval/plans/](../../eval/plans/), and the graders in
  [eval/](../../eval/).
