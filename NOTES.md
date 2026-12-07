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

## Open questions for M1/M4 (decide before M1)
- Stale `busy` after a denial or interrupt: proposed fix is a stuck timeout on the
  dashboard plus a `Notification` (`permission_prompt`) hook.
- Relay prompts: short, single-line, with a nonce like `[obs-relay 3f9a]`, matched
  by substring, not by a whole-text SHA-1 (changes SPEC section 7).

## Next step
Settle the two open questions with the user, then build M1 (SPEC.md section 12).
