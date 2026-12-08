# Notes

## Working on
M6 done: pushed, Pages live at igosain08.github.io/observatory (custom layout in
docs/_layouts + docs/assets/css, no theme), submission.txt filled. README, MIT
LICENSE, CI (.github/workflows/tests.yml) added. Next: stretch goals, only if asked.

## Done
- M0 `obs doctor`; M1 `state.py` + every probe handler (SPEC 7); M2 `paths.py`,
  `plan.py`, `obs plan`; planner rule: done_when checkable in the task's own worktree.
- M3 `tmux.py`, `launch.py`, templates/, `obs launch/stop/clean`, placeholder
  `obs watch` (parses limits, waits). Live run on obs-demo passed.
- M4 `relay.py` (policy, phases, continue prompts, stall), `watch.py` (Rich
  dashboard, keys q / r<n>, limits.json with pid), `obs relay`. 221 tests pass.
  Live: notes-core relayed on its own (hard, 60.8k -> 42.1k) and carried on.
- Anchored excludes; user prompt pauses continue until next commit (10a69b4).
- M5 `merge.py`, `obs merge-check [--keep]`: dependency order, conflicts with
  files, missing branches, outside-owns report (warning only), tests with tail.
  Live: run-3 branches merge and pass; planted obs/clash conflicted on
  notes/store.py and md-export still merged after it.
- After M5: done-when "passing" only after every step (698d4c3), `--model` on
  plan and launch (bf66186), watch ignores early "passing" (e579d9e). 246 tests.
- M6 demo (Opus plan, Sonnet agents, lowered limits): core relayed on its own
  (soft+commit, 56,784 -> 42,747, 11 s); 8 commits in 1 min 53 s; merge-check
  passed, 66 tests. Files in docs/demo-run/; attempt 1 in docs/demo-run-attempt1/.

## Demo
- `~/projects/obs-demo`: the M6 demo repo (plan core/transfer/cli; branches
  obs/core, obs/transfer, obs/cli, all merged-check clean).
- `~/projects/obs-demo-attempt1`: M6 attempt 1 (no relay). `~/projects/obs-demo-
  before-m6`: run-3 branches (obs/notes-core, obs/md-export) and m4-run1/2.
- A goal needs several committed steps per agent to relay at the test limits.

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
  "needs you"; a new commit clears it.
- A user prompt (untagged) pauses continue prompts until the agent's next commit.
  The launch start prompt is tagged `[obs-relay start]` so it does not count.
- merge-check: scratch worktree in a fresh temp dir, kept on any failure; merge
  commits use identity "obs merge-check"; a missing branch fails the check;
  files outside owns are only reported.
- Excludes are anchored (`/.obs/`, `/.work/`, `/CLAUDE.local.md`). Repos launched
  before this keep their old unanchored lines too; harmless, remove by hand.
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
Confirm the CI run on GitHub is green. Stretch goals (SPEC 12) only if the user asks.
