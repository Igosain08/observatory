# Notes

## Working on
M2 done. Next: M3 (launch and tmux).

## Done
- M0: `obs doctor` (`--live` adds a real `claude -p` check), `obs-probe` debug mode,
  all eight "To confirm" items answered in `docs/platform-notes.md`.
- M1: `state.py` (locked, atomic state writes; `events.jsonl`), every `obs-probe`
  handler in SPEC 7, M1 checks answered in SPEC 7 and `docs/platform-notes.md`.
  Hand-run session passed every "Done when" item. 64 tests pass. The `PostToolUse`
  counts are done, so M4 keeps the early trigger.
- M2: `paths.py`, `plan.py` (repo summary, prompt, `claude -p` planner with
  `--strict-mcp-config`, parse + one retry, validation, plan.yaml), `obs plan`.
  Minimal `demo/` pulled forward from M6. Real run on the demo: one call, 25 s, a
  valid 2-task plan (store; api + docs, depends on store). 134 tests pass.

## Demo
- Make the demo repo: `demo/make-repo.sh` (default `~/projects/obs-demo`). It refuses
  any path inside a git repo, so it is never nested in this repo.
- Demo goal: `obs plan "add tags and search to notes"`.
- The app is standard library only, tests are `unittest` (`python3 -m unittest -q`,
  8 tests, well under a second). Files split as storage (`notes/models.py`,
  `notes/store.py`), API (`notes/api.py`), docs (`docs/api.md`, `README.md`).
- `~/projects/obs-demo` exists now, with `.obs/plan.yaml` from the M2 run.

## Half-done or broken
- Nothing writes `.obs/limits.json` yet (`obs watch`, M4). The status line leaves
  the limits out until then. No failing tests.

## Decisions
- tmux interactive sessions, not background ones (no context usage, can't be messaged).
- `OBS_PROBE_DEBUG=1` turns on `<OBS_HOME>/probe-debug.jsonl`.
- `obs doctor` lives in `doctor.py`; real `claude -p` only with `--live`.
- What failed: the probe's first run after install took 261 ms (bytecode compile), so
  doctor now does an untimed warm-up first; warm runs take ~20-30 ms.
- State writes hold `fcntl.flock` on `agents/<name>.lock`, so a status line call and a
  hook running at once don't lose updates. M4's relay must use `update_state` too.
- `prev_session_id` (not in SPEC 3): the status line ignores late payloads from the
  session `/clear` replaced. The status line sets `session_id` only when unknown;
  hooks set it otherwise.
- `session-start` with `startup`, `clear` or `resume` sets `idle`; `compact` changes
  nothing.
- `hook post-tool` is registered for `PostToolUse` and `PostToolUseFailure` (SPEC 6).
- Status line: `<name> · ctx 84k 9% · 150k/220k`, `ctx ?` when unknown.
- `obs plan` (not in SPEC 5): adds `.obs/` to `.git/info/exclude`; copies an existing
  plan.yaml to `plan.yaml.bak` before overwriting; still writes the plan when it has
  errors but exits 1. Default `--agents 3`, `--base` = current branch.
- Validation extras: field types, missing branch -> `obs/<name>`, branch names
  checked with `git check-ref-format`, duplicate branches, globs matching nothing
  warn. Globs: `*` within a directory, `**` across, trailing `/` = whole directory.
  `validate(plan, root)` with no maximum is what `obs launch` should call (M3).
- plan.yaml uses block-style lists (long warnings were unreadable inline).
- Stale states after "No" (`waiting`) and Esc (`busy`) last until the user's next
  prompt. Settled: the dashboard shows `needs you?` for an agent `busy` or `waiting`
  with no hook call for 10 min (SPEC 9). The relay never acts on either state.

## Platform answers
Detail and payloads: `docs/platform-notes.md`; M1 payloads in `tests/payloads/`.
- M0 3: `used_percentage` null until the first response. A fresh session is ~39k
  tokens, 10% (1M window).
- M0 4: no send-keys delay. Prompts over ~1000 chars arrive wrapped in
  `<pasted_content>`.
- M0 5: `/clear` fires `SessionStart` `source: clear`, new session id, no
  `UserPromptSubmit`.
- M1 1: after "No" to a permission prompt, no hook fires at all (4.5 min): agent
  stays `waiting`. After Esc, nothing either: agent stays `busy`. `idle_prompt`
  fires only 60 s after a normal `Stop`. So the `idle_prompt` busy -> idle rule
  rarely helps.
- M1 2: `total_input_tokens` = current context (sum of `current_usage` inputs).
- M1 3: failed Bash fires only `PostToolUseFailure` (`error`, no `tool_response`).
- The user's default permission mode is auto; Shift+Tab once gives manual mode.

## Open questions
- None.

## Future work
- `obs plan`'s table squeezes the "Done when" column at 80 columns; consider
  printing done-when under the table instead.
- Detect stale `busy`/`waiting` sooner by checking the pane with `tmux capture-pane`
  for an empty input box.

## Next step
Build M3 (SPEC.md section 12). Use `~/projects/obs-demo`.
