# Notes

## Working on
M0 done (commit 8806c34). Next: M1 (probe and state).

## Done
- M0: `obs doctor` (`--live` adds a real `claude -p` check), `obs-probe` debug mode,
  all eight "To confirm" items answered in `docs/platform-notes.md`. 19 tests pass.

## Half-done or broken
- `obs-probe` only logs and prints `<agent> · ctx <pct>%`. State files, `relay at`,
  busy/idle are M1. No failing tests.

## Decisions
- tmux interactive sessions, not background ones (no context usage, can't be messaged).
- `OBS_PROBE_DEBUG=1` turns on `<OBS_HOME>/probe-debug.jsonl`.
- `obs doctor` lives in `doctor.py`; real `claude -p` only with `--live`.
- What failed: the probe's first run after install took 261 ms (bytecode compile), so
  doctor now does an untimed warm-up first; warm runs take ~20 ms.

## Platform answers (from M0)
Detail and sample payloads: `docs/platform-notes.md`. Items 1, 2, 7, 8 as in SPEC.
- 3: `used_percentage` is null until the first response, then an integer.
  A fresh session starts at ~10%.
- 4: no delay needed between `send-keys -l` and Enter. Prompts over ~1000 chars
  reach the hook wrapped in `<pasted_content>`, so `prompt` != sent text.
- 5: `/clear` gives `SessionStart` `source: clear`, a new session id, and
  `CLAUDE.local.md` is re-read. It fires no `UserPromptSubmit`.
- 6: no `Stop` while a permission prompt waits, and none after a denial
  (denial counts as an interrupt).

## Settled in SPEC.md (commit "Update spec with M0 findings and adaptive relay")
- Stale `busy` after a denial or interrupt: `Notification` hook sets `waiting` on
  `permission_prompt`/`elicitation_dialog`; `idle_prompt` turns `busy` into `idle`;
  the dashboard shows `stuck?` after 10 min busy with no hook call (SPEC 7, 9).
- Relay prompts: one line, under 300 chars, start with `[obs-relay <id>]`; the probe
  stores the id as `last_prompt_tag` by substring match. No SHA-1 (SPEC 7, 8).
- Relay uses token limits (min growth 60k, soft 150k, hard 220k), not one threshold.

## M1 checks (SPEC 7, "To confirm in M1")
- Does a `Notification` fire after "No" to a permission prompt, and what state is
  the agent in when `idle_prompt` arrives?
- New: is `total_input_tokens` the current context size, not a running total over
  turns? If a running total, use the `current_usage` input fields.
- New: does a failed `Bash` reach `PostToolUse`, or only `PostToolUseFailure`?
  If only the latter, register `hook post-tool` for it too.

## Next step
Build M1 (SPEC.md section 12).
