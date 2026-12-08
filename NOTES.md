# Notes

## Working on
M2 done (e56f872). Next: M3 (launch and tmux), on `~/projects/obs-demo`.

## Done
- M0 `obs doctor`; M1 `state.py` + every probe handler (SPEC 7); M2 `paths.py`,
  `plan.py`, `obs plan` (real run: valid 2-task plan). 134 tests pass.

## Demo
- `demo/make-repo.sh [DEST]` (default `~/projects/obs-demo`; refuses paths in a repo).
  Goal: "add tags and search to notes". Its plan.yaml: `store`, `api` (needs store).

## Half-done or broken
- No failing tests. Nothing writes `.obs/limits.json` until `obs watch` (M4).

## Decisions
- State writes use `update_state` (lock), M4's relay too. Extra `prev_session_id`.
- `obs plan` extras: excludes `.obs/`, keeps `plan.yaml.bak`, writes plan even with
  errors but exits 1. M3 `obs launch` should call `load_plan` + `validate(plan, root)`.
- plan.yaml is block style (inline lists made long warnings unreadable). Failed:
  probe's first run took 261 ms (bytecode compile), so doctor warms up first.

## Platform answers
- Fresh session ~39k tokens (10% of 1M). No send-keys delay; prompts >1000 chars
  arrive wrapped in `<pasted_content>`. `/clear`: `SessionStart` clear, new id.
- No hook fires after "No" (stays `waiting`) or Esc (stays `busy`); `idle_prompt`
  only 60 s after a normal `Stop`. `total_input_tokens` = current context.
- Default permission mode is auto (Shift+Tab: manual). `--strict-mcp-config` keeps
  status line and hooks; "no MCP servers load" still to check in M3.

## Open questions
- None.

## Future work
- `obs plan` table squeezes "Done when" at 80 columns; print it under the table.
- Catch stale busy/waiting sooner via `tmux capture-pane` (empty input box).

## Next step
Build M3 (SPEC 6, 12): `obs launch`, `obs stop`, `obs clean`, tmux wrapper.
