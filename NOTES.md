# Notes

## Working on
M3 done. Next: M4 (relay and dashboard), on `~/projects/obs-demo`.

## Done
- M0 `obs doctor`; M1 `state.py` + every probe handler (SPEC 7); M2 `paths.py`,
  `plan.py`, `obs plan`; planner rule: done_when checkable in the task's own worktree.
- M3 `tmux.py`, `launch.py`, templates/, `obs launch/stop/clean`, placeholder
  `obs watch` (parses limits, waits). 161 tests pass. Live run on obs-demo passed.

## Demo
- `demo/make-repo.sh [DEST]` (default `~/projects/obs-demo`; refuses paths in a repo).
  Goal: "add tags and search to notes". Plan: `store`, `api` (needs store; tests
  against a fake store). Branches `obs/store`, `obs/api` hold step-1 commits from
  the M3 run; delete them or re-run make-repo.sh for a fresh demo.

## Half-done or broken
- No failing tests. Nothing writes `.obs/limits.json` until `obs watch` (M4).

## Decisions
- State writes use `update_state` (lock), M4's relay too. Extra `prev_session_id`.
- plan.yaml is block style. `obs plan` keeps `plan.yaml.bak`, writes even with errors.
- `obs launch` pre-trusts the main repo root in `~/.claude.json` (user's choice over
  manual or tmux auto-answer). Trust is keyed by repo root, covers all worktrees.
  Copies the file to `~/.claude.json.obs-backup` first and prints the change.
- CLAUDE.local.md rule: keep going between steps; stop at done-when or when blocked
  (blocker under "Open questions", commit, stop). Added after M3 agents paused.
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
- None.

## Future work
- `obs plan` table squeezes "Done when" at 80 columns; print it under the table.
- Catch stale busy/waiting sooner via `tmux capture-pane` (empty input box).
- `obs clean` loses STATUS.md (excluded, uncommitted); a later re-launch on the
  same branch starts from "Current step: start" despite earlier commits.

## Next step
Build M4 (SPEC 8, 9, 12): `relay.py`, `watch.py`, `obs relay`. Replace the
placeholder `obs watch` in `cli.py`.
