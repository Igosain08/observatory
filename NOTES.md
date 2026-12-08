# Notes

## Working on
M4 done. Next: M5 (merge check), on `~/projects/obs-demo`.

## Done
- M0 `obs doctor`; M1 `state.py` + every probe handler (SPEC 7); M2 `paths.py`,
  `plan.py`, `obs plan`; planner rule: done_when checkable in the task's own worktree.
- M3 `tmux.py`, `launch.py`, templates/, `obs launch/stop/clean`, placeholder
  `obs watch` (parses limits, waits). Live run on obs-demo passed.
- M4 `relay.py` (policy, phases, continue prompts, stall), `watch.py` (Rich
  dashboard, keys q / r<n>, limits.json with pid), `obs relay`. 221 tests pass.
  Live: notes-core relayed on its own (hard, 60.8k -> 42.1k) and carried on.

## Demo
- `demo/make-repo.sh [DEST]` (default `~/projects/obs-demo`; refuses paths in a repo).
- Current plan.yaml (bak = old 2-task plan): goal "add tags and search, per-note
  revision history with an undo endpoint, and Markdown export of all notes";
  tasks `notes-core` (owns models/store/api/docs/tests) and `md-export`
  (`notes/export.py`). "add tags and search" alone is too small to relay at the
  test limits (agents finish in 2 steps).
- Branches `obs/notes-core`, `obs/md-export` hold finished run-3 work: good input
  for M5 merge-check. `m4-run1/*`, `m4-run2/*` are older test runs, safe to delete.

## Half-done or broken
- No failing tests.

## Decisions
- State writes use `update_state` (lock), M4's relay too. Extra `prev_session_id`.
- plan.yaml is block style. `obs plan` keeps `plan.yaml.bak`, writes even with errors.
- `obs launch` pre-trusts the main repo root in `~/.claude.json` (user's choice over
  manual or tmux auto-answer). Trust is keyed by repo root, covers all worktrees.
  Copies the file to `~/.claude.json.obs-backup` first and prints the change.
- CLAUDE.local.md: commit each step, then end the turn with a one-line summary, no
  questions; watch sends tagged "continue" (SPEC 8, "Continue prompts"). Agents set
  "Done-when check: passing" and "Current step: done". Straight-through work (tried
  first) left the relay no idle moment before the last step.
- Relay extras in the relay dict: started, tokens_before, status_mtime,
  done_pending, force, nudges, nudge_at, nudge_head, nudge_id, stalled, stalled_at.
  Resume timeout 60 s (spec named none). 2-minute cooldown gates relays only.
- `obs relay` sets `relay.force`; watch carries it out. Stalled agents show
  "needs you"; a new commit or an untagged user prompt clears it.
- Re-launch reuses worktrees and keeps STATUS.md; resets agent state files.
  `obs clean` refuses while the tmux session runs, even with `--force`.
- Session name `obs-<repo>` (gives `obs-obs-demo`); panes.json has session,
  agents, watch. No attach without a TTY: prints `tmux attach -t ...`.

## Platform answers
- Fresh session ~40k tokens. No send-keys delay; prompts >1000 chars arrive wrapped
  in `<pasted_content>`. `/clear`: `SessionStart` clear, new id.
- No hook fires after "No" (stays `waiting`) or Esc (stays `busy`); `idle_prompt`
  only 60 s after a normal `Stop`. `total_input_tokens` = current context.
- `--strict-mcp-config`: user + claude.ai MCP servers off, built-in
  `claude-in-chrome` still on. `/mcp` does not fire `UserPromptSubmit`.
- tmux panes run brew's claude 2.1.304; plain shell has 2.1.339.

## Open questions
- A continue prompt also follows a turn the user started by typing (untagged), if
  STATUS.md is not done. Fine so far; revisit if it gets in the way.

## Future work
- Exclude `/CLAUDE.local.md` (anchored) instead of `CLAUDE.local.md`: the unanchored
  line also hides nested files. It hid `templates/CLAUDE.local.md` here, so M3
  committed without it (fixed in M4 by renaming it `claude-local.md`).
- `obs plan` table squeezes "Done when" at 80 columns; print it under the table.
- Catch stale busy/waiting sooner via `tmux capture-pane` (empty input box).
- `obs clean` loses STATUS.md (excluded, uncommitted); a later re-launch on the
  same branch starts from "Current step: start" despite earlier commits.

## Next step
Build M5 (SPEC 10, 12): `merge.py`, `obs merge-check`. Try it on `obs/notes-core`
+ `obs/md-export` in obs-demo.
