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

| Hypothesis (pre-registered) | Small: JSON Schema, 350 tests | Big: jq clone, 945 tests |
|---|---|---|
| H1 time: C reaches A's final score in at most 70% of A's time | holds (48%) | **fails**: C ended 4 tests below A, at 70.6% of A's time |
| H2 quality: C within 5 points of A | holds (equal) | holds (−0.5) |
| H3 price: C's tokens relative to A's | 1.78× | 1.03× |
| H4 size: C's time advantage larger on the big task | | **fails** (48% then 70.6%) |
| **Observatory helps (H1 and H2)** | **yes** | **not shown** |

One run per setup and size, so each result is a single observation. The agents
had a 1M-token context window and A peaked at 244k, so these runs test parallel
work more than the relay.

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
