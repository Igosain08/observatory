# Demo run, attempt 1 (no relay)

Goal: "add three things: tags, search, per-note revision history and an undo
endpoint in the store and API; a Markdown export module for all notes; and a
command-line tool to list, search and export notes". Three agents, limits
`--soft 50k --hard 60k --min-growth 15k`, all on the default model.

No relay fired. `store-api` finished its last step at 59,473 tokens, 527 under
the 60k hard limit; `export` and `cli` grew under 9k each.

## The early "passing" example

The `cli` agent planned two steps. After step 1 its tests passed, so it set the
done-when marker even though step 2 (README) was still to do. Continue prompts
stop once STATUS.md says the done-when check is passing, so the agent sat idle
with its last step undone. Its STATUS.md, captured during the run (the file
itself was removed with the worktree by `obs clean`; `.work/` is never
committed):

```text
Current step: 1 of 2 done (notes/cli.py and tests/test_cli.py)
Next step: 2 - document the CLI, notes/export.py and notes/cli.py in README.md
Last step: no
Done-when check: passing
```

Fixes: commit 698d4c3 tells agents to set "Done-when check: passing" and
"Current step: done" only once every step is finished, and commit e579d9e makes
`obs watch` ignore "passing" while STATUS.md still lists steps ("Last step: no"
or a real "Next step").

Files: `plan.yaml`, `plan-output.txt` / `.ansi` (the plan table),
`events.jsonl`, `agents/*.json` (final agent state).
