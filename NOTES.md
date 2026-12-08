# Notes

## Working on
M6 done, pushed, Pages live, CI green. Comparison planned, NOT started (needs "go").

## Done
- M0–M5 all commands; then `--model`, "passing" only after every step.
- M6: demo (relay 56,784 -> 42,747 in 11 s; 66 tests) in docs/demo-run/; page with
  own layout; README, MIT LICENSE (Igosain08), CI (ubuntu+macos), submission.txt.

## Demo
- `~/projects/obs-demo` (M6); `-attempt1` (no relay); `-before-m6` (run 3).

## Half-done or broken
- None. 246 tests pass locally and on CI.

## Decisions
- Comparison plan (user-approved shape): JSON Schema 2020-12 validator, graded by
  hidden JSON-Schema-Test-Suite (clone outside repo, pinned; needs user OK).
  Two sizes only: small (validation keywords) and big (+applicators, local $ref),
  big scope picked from small run's context growth so A passes ~300k and one C
  agent passes 150k; prediction committed before big run; no re-sizing after.
  A = 1 agent, same frozen Opus plan, relay off; C = 3 Sonnet agents. Est. $25–50.
- Add to SPEC 12: M7 switches, eval/ scripts, PROTOCOL.md, small run; M8 big run
  and "Does it help?" page section. Pages: no theme; demo-run links go to GitHub.

## Platform answers
- Fresh session ~40k, +~1.5k/call; auto-compact ~900k. Usage in ~/.claude/projects/.
- tmux panes run brew's claude 2.1.304; shell has 2.1.339 (pin before comparison).

## Open questions
- User OK to clone JSON-Schema-Test-Suite; optional second big run.

## Future work
- Failed: `--no-relay` also stops continues (M7 splits it); minimal theme was unstyled.
- `obs clean` loses STATUS.md; plan table squeezes "Done when"; capture-pane idle.

## Next step
On "go": M7 per Decisions above, starting with SPEC 12 entries and the switches.
