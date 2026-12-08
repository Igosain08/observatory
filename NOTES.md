# Notes

## Working on
M7 done (not pushed). Next: M8, the big run (jq clone) and the page section.

## Done
- M0–M6 all commands, demo, Pages site, CI. 283 tests pass locally.
- M7: `--no-relay` / `--no-continue` split; probe logs `waiting`; `eval/` (setup,
  grade, usage, timeline, report, jqsuite) + tests; PROTOCOL.md committed first.
- Small run (JSON Schema, 350 tests): A 1.5 min 99.4% $0.20; C 0.7 min 99.4% $0.37,
  merge check clean. In docs/eval/. Plan frozen in eval/plans/small.yaml.

## Decisions
- Big run = jq clone (user chose it over full JSON Schema: that task can't reach
  300k; A grew 40k->52k). Graded by jq's tests at 23f17c3, 945 tests; real jq
  1.7.1 scores 81.7% through the harness, stub 1.5%. Prediction in PROTOCOL.md:
  A peak 250-400k, a C relay fires, scores 50-85%. No re-sizing after the run.
- Pinned Claude Code 2.1.304 (brew). Launch with `PATH="/opt/homebrew/bin:$PATH"`
  or panes get ~/.local/bin's auto-updating claude. Transcripts record versions.
- Panes run in Claude Code's auto mode (default), same for A and C (a Deviation).

## Big-run steps (M8)
1. `uv run python eval/setup.py plan --size big`, then the printed `obs plan ...
   --model opus`; review (fix only validation errors); `setup.py freeze --size big`.
2. `setup.py run --size big --cond A --run 1`; launch with the PATH above; watch
   with scratchpad-style watcher (stop rule: all done / 30 min no commit / 4 h).
3. Same for C; `obs merge-check`; `setup.py integrate` only if it fails.
4. `eval/report.py <run repo>` for each; then the "Does it help?" page section.

## Demo
- `~/projects/obs-demo` (M6). Eval runs in `~/projects/obs-eval/`.
- Suites outside the repo: `~/projects/JSON-Schema-Test-Suite`, `~/projects/jq-suite`.

## Open questions
- Optional second big run (decide after the first).

## Future work
- `obs clean` loses STATUS.md; plan table squeezes "Done when"; capture-pane idle.
