# Comparison protocol: Observatory vs one agent

This file is written and committed before the first run. Anything changed after a
run has started is listed under "Deviations" at the end, with the reason, and the
git history shows when each line was written.

## Question

On the same goal, does Observatory with parallel agents (condition C) beat one
Claude Code agent (condition A), and does the answer change between a small task
and a bigger one?

## Hypotheses and decision rule

- **H1 (time):** C reaches A's final score in at most 70% of A's wall-clock time.
- **H2 (quality):** C's final score is within 5 points of A's (or above it).
- **H3 (cost):** C uses at most 2x A's tokens.
- **H4 (size):** C's time advantage is absent or small on the small task and
  larger on the big one.

**Decision rule.** At a given size, "Observatory helps" only if H1 and H2 both
hold. H3 is reported as the price, not as a pass or fail. There is one run per
condition and size (a second big run is optional), so every result is a single
observation: no averages, no claims of significance.

## Task and grading

- **Task:** build `jsonschema_lite.validate(instance, schema) -> bool`, a JSON
  Schema draft 2020-12 validator in pure Python, standard library only. Each run
  repo starts from `eval/starter/`, with the size's keyword list in README.md and
  visible examples in `examples/cases.json` (written for this protocol, not taken
  from the suite). The agents check their work with `python3 examples/run.py`.
- **Hidden grader:** the official
  [JSON-Schema-Test-Suite](https://github.com/json-schema-org/JSON-Schema-Test-Suite)
  at commit `e2a68a15cd490750fd6b95e604e4054d7d978d1f`, cloned to
  `~/projects/JSON-Schema-Test-Suite`, outside every run repo. `eval/grade.py`
  refuses any other commit.
- **Which tests:** for a size, the files in `eval/suite.py`'s scope, the cases
  compatible with 2020-12, without tags (format) or external schemas, and whose
  schemas use only the size's keywords. **Score** = tests passed / tests in scope.
- **Small scope:** `type`, `enum`, `const`, `boolean_schema`, numeric
  (`minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`),
  string (`minLength`, `maxLength`, `pattern`), arrays (`minItems`, `maxItems`,
  `uniqueItems`), objects (`minProperties`, `maxProperties`, `required`):
  **350 tests**.
- **Floor:** a validator that always returns `true` scores **50.3%** on the small
  scope. Scores are read against that, not against 0.
- The grader runs the code in a separate `python -I` process; a test that raises,
  returns a non-bool, or takes over 2 s fails.

## Conditions

| | A: one agent | C: Observatory |
|---|---|---|
| Plan | The frozen plan, merged into one task (`eval/setup.py solo`): the same parts, files and agreed interfaces, as steps in dependency order | The frozen plan as it is |
| Agents | 1 | One per task of the plan |
| Model | Sonnet (`obs launch --model sonnet`) | Sonnet |
| Relay | Off (`--no-relay`); Claude Code's own auto-compact applies | On, default limits (`--min-growth 60k --soft 150k --hard 220k`) |
| Continue prompts | On | On |

The same everywhere:

- **Frozen plan.** Opus plans each size once (`eval/setup.py plan`, then
  `obs plan ... --model opus`). The operator reviews the table but may fix only
  validation errors, which are recorded here. `eval/setup.py freeze` copies it to
  `eval/plans/<size>.yaml` and refuses to replace it. The planner's cost counts
  once, for both conditions, and is reported separately.
- **Claude Code 2.1.304**, the Homebrew install, which does not auto-update.
  Every run's transcripts record the version; `report.py` lists them, and a run
  whose agents used any other version is marked as such. No `brew upgrade` until
  the comparison is over.
- **Permissions and tools:** the starter's `.claude/settings.json` allows editing,
  `python3`, `git` and a few read-only commands, and denies web search, web fetch,
  pip, curl, wget and reading the suite's folder. No MCP servers (Observatory's
  default `--strict-mcp-config`).
- **Never two runs at once:** they would share the account's rate limits. Order:
  A, then C.

## Procedure for one run

1. `uv run python eval/setup.py run --size <size> --cond <A|C> --run 1` makes
   `~/projects/obs-eval/<size>-<cond>1` from the starter (one commit on main) and
   the frozen plan.
2. Start it with the command `setup.py` prints:
   `obs launch --model sonnet` (C) or `obs launch --model sonnet --no-relay` (A).
   The run starts at the first `launched` event.
3. **Operator rules.** Do not type into agent panes, except:
   - A permission prompt: approve it if the command only works inside the run's
     own worktree; otherwise deny it. Each wait is logged as a `waiting` event.
   - "needs you" in the dashboard (a stall or a failed relay): type
     `Continue with the next step in STATUS.md.` once, and nothing else.
   - Every untagged prompt is logged (`continue_paused`) and counted as an
     intervention.
4. **Stop rule:** stop (`obs stop`) when the first of these happens:
   - every agent's STATUS.md says `Current step: done`;
   - no new commit on any task branch for 30 minutes;
   - the time cap: 2 hours (small), 4 hours (big).
5. **Integration, C only.** Run `obs merge-check`. If it passes, the merged result
   is final. If it fails, run `uv run python eval/setup.py integrate --size <size>
   --cond C --run 1`, which merges every task branch onto `obs/integration`
   (conflict markers left in), and start one Sonnet session there with the prompt
   it prints. Stop it after 25% of C's run time at most. Its commits, time and
   tokens count for C.
6. **Report:** `uv run python eval/report.py ~/projects/obs-eval/<size>-<cond>1`
   writes `docs/eval/<size>/<cond>-1/` and rebuilds `docs/eval/results.md`.

## Measurements

| Metric | Definition |
|---|---|
| Wall-clock time | From the first `launched` event to the last scored commit (C: including integration) |
| Final score | The score of the last point in the timeline: A's branch, or C's branches merged (or obs/integration) |
| Time to 50/80/95% | The first commit whose state reaches that score. The state at a C commit is every branch's latest commit so far, merged in plan order; a branch that conflicts is left out |
| Tokens and cost | Every API response in the run's transcripts (worktrees, subagents, sessions after `/clear` or compaction), counted once, at the prices in `eval/usage.py` |
| Peak context | Per agent, the largest input (fresh + cache write + cache read) of one call |
| Interventions | User prompts, permission waits, stalls and failed relays, from `events.jsonl` |
| Relays and compactions | `relay_done` events (C); `compact_boundary` records in transcripts (A and C) |

## The big run: a jq clone

Written after the small run and before the big one.

**Why the task changed.** The plan was to grow the JSON Schema scope until the
single agent's context passed about 300k tokens. The small run showed that this
cannot work: run A's context grew only from 40k to 52k over 9 calls, about 4k per
part of the plan. Even the full 2020-12 spec would predict a peak of roughly
120-160k for A, and no relay in C at the default 150k limit. With the user's
agreement the big run uses a larger task instead.

- **Task:** build `jqlite`, jq 1.8 in pure Python: `jqlite.compile(text)` (raises
  `JqError` on a compile error) and `program.run(value)` (an iterator over the
  outputs). The scope is in `eval/starter/jq/README.md`: the whole language and
  every builtin except modules, extra inputs, the environment and file names.
  Visible examples: 49 cases in `eval/examples/big.json`, written for this
  protocol and checked against the real jq.
- **Hidden grader:** jq's own test files at
  [jqlang/jq](https://github.com/jqlang/jq) commit
  `23f17c33b99de21bf0391a44586dd79299f7f815` (jq-1.8.2-93), cloned to
  `~/projects/jq-suite`: `jq.test`, `man.test`, `onig.test`, `manonig.test`,
  `base64.test` and `uri.test`, not `optional.test`. The rules mirror jq's
  harness (`src/jq_test.c`): the outputs must equal the expected values in order,
  with nothing extra, and an error after the last expected output still passes.
  Two differences: a `%%FAIL` test passes on any compile error, without matching
  jq's message text, and tests are left out when their program uses modules,
  `input`/`inputs`, `env`/`$ENV`, `input_filename` or `$__prog_args`, or when their
  JSON uses `nan`, which Python cannot parse. That leaves **945 tests**. Each test
  may take 5 s; the runner sets `TZ=UTC`.
- **Reference points:** the stub scores 14 of 945 (1.5%), the `%%FAIL` tests,
  since it raises on everything. The real jq 1.7.1 (`/usr/bin/jq`, run through the
  same harness) scores **81.7%**, missing mostly what 1.8 added.
- **Kept from the small run:** conditions, model, Claude Code version, operator
  rules, stop rule (4-hour cap), integration rule and measurements. Opus plans the
  big task once, as before. The starter also denies running `jq` and reading the
  jq clone, and its CLAUDE.md forbids using jq's source, tests or manual.

**Prediction**, from the small run's ~1.35k tokens of growth per call and a jq
clone of several thousand lines that has to be debugged against its examples:

- A's peak context reaches **250k-400k** (central guess 300k), with no
  compaction.
- At least one C agent passes **150k**, so at least one relay fires in C.
- Final scores: A and C both between 50% and 85%.

If these miss, that is reported as it is. The big run is not re-sized or re-run
to hit them.

## The 200k-window run (big, run 2)

Written after big run 1 and before run 2.

**Why.** In run 1 every agent had a 1M-token auto-compact window. A peaked at
244k (24% of it) and never compacted, so a single agent was never hurt by the
problem the relay exists to solve. Run 2 shrinks the window so that it is.

- **Same as run 1:** the frozen plan `eval/plans/big.yaml` (not re-planned),
  starter, grader, models, Claude Code 2.1.304, conditions, relay limits for C
  (defaults: `--min-growth 60k --soft 150k --hard 220k`), operator rules, stop
  rule and integration rule.
- **One change:** every agent, in A and C, and any integration agent, runs with
  `claude --autocompact 200k` (`obs launch --autocompact 200k`). Checked by hand
  first (docs/platform-notes.md, M9): with 200k, Claude Code compacted on its own
  at about 168k-171k tokens. C's hard limit (220k) is above that, so in practice
  only the soft limit (150k, at an idle moment after a commit) can relay before
  Claude Code compacts.
- **Runs:** `big/A-2`, then `big/C-2`. They are compared with each other. Run 1 is
  compared only descriptively (what the smaller window cost each setup).
- **Hypotheses and decision rule:** H1-H3 and the rule as above, applied to A-2
  and C-2.

**Prediction:**

- A compacts at least once (it passed 170k in run 1).
- C relays at least once, and compacts fewer times than A. The risk: the relay
  acts only when an agent is idle, and an agent in a long turn can cross 150k and
  reach about 168k before it stops, so Claude Code compacts first.
- A takes longer than in run 1 (20.3 min) and does not score higher (88.3%).
- H1 and H2 hold, so "Observatory helps" with a 200k window.

If these miss, that is reported as it is. Run 2 is not re-run to hit them.

## Deviations

- **Permission mode (small runs).** Every agent pane showed Claude Code's "auto
  mode" (2.1.304's default here; not set in any settings file), so few or no
  permission prompts could appear. It applied to A and C alike and was left as it
  was. No `waiting` events were logged in either small run.
- **Launch PATH.** The runs were launched with `/opt/homebrew/bin` first in PATH,
  so the panes ran the pinned 2.1.304 rather than the auto-updating install in
  `~/.local/bin` (2.1.340 on the day). The transcripts confirm 2.1.304 for every
  agent session.
- **Big task (before the big run).** The big run is a jq clone instead of a
  larger JSON Schema scope; see "The big run: a jq clone" for why. Decided with
  the user after the small run, before any big-run planning.
- **Watcher stop (big run C).** The operator's watcher script matched "Current
  step: done" anywhere in a line, so it reported "all done" at 11.9 min while
  `core`'s STATUS.md read "Current step: 3 done; step 4 ... not started". The
  operator checked STATUS.md by hand, nothing was stopped, and the agent was not
  touched; the watcher was fixed to match Observatory's own rule and restarted.
  Each run was stopped only after every agent's STATUS.md was checked by hand.
- **Integration launch (big run C).** The merge check failed (2 of 49 examples),
  so the integration agent ran per the integration rule: started by hand in its
  own tmux session with the pinned Claude Code and `--strict-mcp-config`, as
  `obs launch` starts task agents. It committed after 59 s, within the 25% cap
  (3.2 min).
- **Timeline merge commits (after the big run).** `setup.py integrate` merges the
  branches one by one, and the timeline first scored each of those merge commits,
  which showed partial merges (61.1%, 76.9%) made in the same second. They are
  now left out; the full merge is already the timeline's last merged-tree row.
  No final score, time or token count changed.
- **Recorded version (all runs to big run 2 A).** `eval.json`'s `claude_version`
  came from the operator's shell (the auto-updating install: 2.1.340, then
  2.1.341), not from the pinned Claude Code the panes ran. The agents' transcripts
  show 2.1.304 in every run (`claude_versions` in each `summary.json`), and the
  process for big run 2 A was checked as `/opt/homebrew/Caskroom/claude-code/2.1.304`.
  `setup.py` now asks the same `claude` as the launch command; the old files are
  left as they were written.
- **Big run 2 C failed on an Observatory bug; rerun as C-3.** At 7.8 min `core`
  had committed step 1 of 4 when a backgrounded command's `<task-notification>`
  reached the prompt hook. obs-probe counted it as a user prompt, so `obs watch`
  paused `core`'s continue prompts, and `core` sat idle (the dashboard showed
  "idle", not "needs you", so the operator rules allowed no typing). With the
  user's agreement the run was stopped at 20 min and graded as it was (1.5%, kept
  in `docs/eval/big/C-2/`), obs-probe was fixed (docs/platform-notes.md, M9 check
  4) with a test, and C was run again as `big/C-3` under the same rules. A-2 is
  compared with C-3. C-2 counts as a failure of Observatory, not as noise.
