# Notes

## Working on
M0 done. Next: M1 (probe and state).

## Done
- SPEC.md, CLAUDE.md and NOTES.md written.
- M0: `obs doctor` (`--live` adds a real `claude -p` check), `obs-probe` debug mode,
  all eight "To confirm" items answered in `docs/platform-notes.md`.

## Half-done or broken
- `obs-probe` only logs (debug mode) and prints `<agent> · ctx <pct>%`. State files,
  `relay at` and busy/idle are M1.

## Decisions
- Interactive sessions in tmux, not background sessions, because background
  sessions expose no context usage and can't be messaged from a script.
- `OBS_PROBE_DEBUG=1` turns on the probe's debug log (`<OBS_HOME>/probe-debug.jsonl`).
- `obs doctor` lives in `doctor.py` (cli.py stays thin). Its real `claude -p` call is
  behind `--live`. The probe timing uses an untimed warm-up run first.

## Platform answers (from M0)
Full detail and sample payloads: `docs/platform-notes.md`.
1. Worktree `.claude/settings.local.json` is honored (status line and hooks).
2. Launch env vars (`OBS_AGENT`, `OBS_HOME`) reach hooks and the status line.
3. `used_percentage` is `null` until the first response, then an integer that grows.
   A fresh session starts at ~10%.
4. `send-keys -l` then `send-keys Enter` works with **no delay**. Long prompts
   (>~1000 chars) arrive in the hook wrapped in `<pasted_content>`, so the hook's
   `prompt` does not equal the sent text.
5. `/clear` via send-keys works: `SessionStart` `source: clear`, new session id,
   `CLAUDE.local.md` re-read. `/clear` fires no `UserPromptSubmit`.
6. `Stop` does not fire while a permission prompt waits, **and not after it is
   denied** (denial counts as an interrupt).
7. `claude -p "<p>" --output-format json --allowedTools "Read,Glob,Grep"` reads files
   with no prompts. One JSON object; text in `result`; also check `is_error` and
   `permission_denials`.
8. Hook entries with no `matcher` work for all three events.

## Open questions for M1/M4 (need a decision)
- Stale `busy` after a denied permission or interrupt: proposed fix is a stuck
  timeout on the dashboard plus a `Notification` (`permission_prompt`) hook.
- Relay prompts: keep them short and single-line with a nonce like
  `[obs-relay 3f9a]`, and match by substring, not a whole-text SHA-1 (SPEC section 7).

## Next step
M1: probe and state (SPEC.md section 12). First settle the two open questions above,
since both change the probe's design in SPEC.md section 7.
