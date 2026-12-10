# Notes

## Working on
M9 done (the 200k-window run), the last milestone in SPEC.md section 12.

## Done
- M0–M6 all commands, demo, Pages site, CI.
- M7: `--no-relay` / `--no-continue`; probe logs `waiting`; `eval/` tooling;
  PROTOCOL.md committed before any run. Small run: A 1.5 min 99.4%, C 0.7 min 99.4%.
- M8: big run (jq clone, 945 hidden tests), Opus plan frozen in eval/plans/big.yaml.
  A 20.3 min 88.3% 5.90M tok $2.94, peak 244k, no compaction. C 14.3 min 87.8%
  6.06M tok $3.05; one relay (core 155k -> 42k, 13 s); merge check failed 2/49
  examples, integration agent fixed it in 59 s. Verdict by the rule: helps on
  small (H1+H2), not shown on big (H1 fails: 4 tests short, 70.6% of A's time);
  H4 fails. "Does it help?" section on the Pages site, chart from eval/chart.py.
- M9: `obs launch --autocompact`; probe ignores `<task-notification>` prompts.
  200k window: A-2 18.6 min 87.5% $2.50, one compaction at 168k. C-2 failed on
  the probe bug (1.5%, kept). C-3 17.1 min 86.2% $3.26, relay at 165k, no
  compaction, merge check clean. Not shown to help (H1 fails: 12 tests short).
- 288 tests pass locally.

## Decisions
- Big run = jq clone (user chose it: JSON Schema couldn't reach 300k). Graded by
  jq's tests at 23f17c3; real jq 1.7.1 scores 81.7% through the harness.
- Pinned Claude Code 2.1.304 (brew). Launch with `PATH="/opt/homebrew/bin:$PATH"`
  or panes get ~/.local/bin's auto-updating claude. Transcripts record versions.
- Panes run in auto mode, same for A and C (a Deviation in PROTOCOL.md).
- Timeline leaves out setup.py's integration merge commits (partial states).
- C-2's failure was handled by stopping it, fixing the bug and rerunning as C-3
  (user's choice); C-2 counts against Observatory.

## Re-running the eval
- `eval/setup.py plan|freeze|run|integrate`, launch with the PATH above, then
  `eval/report.py <run repo>` and `eval/chart.py` (writes docs/_includes/eval-chart.svg).
- Runs live in `~/projects/obs-eval/`, demo in `~/projects/obs-demo`. Suites:
  `~/projects/JSON-Schema-Test-Suite`, `~/projects/jq-suite`.

## Open questions
- SPEC.md section 2 says `used_percentage` is of the auto-compact window; in
  2.1.304 it is of `context_window_size` (platform-notes M9 check 2). Only the
  display uses it. Correct section 2? (Waiting on the user.)
- A longer task with several compactions for A would test the relay harder.

## Future work
- `obs clean` loses STATUS.md; plan table squeezes "Done when"; capture-pane idle.
- Chart has no dark-mode palette (it sits on a light card).
