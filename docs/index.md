---
title: Observatory
---

# Observatory

**Run several Claude Code agents in parallel on one repo, keep each one's context
fresh, and check that their branches merge.**

Observatory is a small Python command-line tool, `obs`. You give it a goal. It
splits the goal into tasks with separate files, starts one Claude Code agent per
task in its own git worktree, shows them side by side in tmux, restarts any agent
whose context fills up without losing its place, and finally merges every branch
in a scratch worktree and runs the tests.

## The problem

One Claude Code session works on one thing at a time, and its context window
fills as it works. Running several sessions by hand on the same repo goes wrong
in predictable ways:

- **They collide.** Two agents edit the same file in the same checkout, or on
  branches that no longer merge.
- **You lose track.** Each agent lives in its own terminal. Which one is waiting
  for you? Which one is nearly out of context?
- **Long sessions degrade.** As the context fills, the agent rereads files and
  repeats failed commands. Starting fresh helps, but only if the new session
  knows what the old one had done.
- **Nobody checks the combination.** Each branch passes its own tests; the merge
  of all of them may not.

Observatory handles each of these: separate worktrees and owned files, one tmux
window with a live dashboard, an automatic **context relay** (hand off, `/clear`,
resume), and a **merge check**.

## What it looks like

[![The plan table from obs plan](images/plan.png)](images/plan.png)
*`obs plan`: the goal split into three tasks, each with the files it owns, the
files it only reads, its dependencies and a done-when check. The warnings below
the table are the interfaces the tasks agreed on.*

[![The tmux window: three agents and the dashboard](images/tmux.png)](images/tmux.png)
*`obs launch`: one pane per agent, each with an Observatory status line
(for example `core · ctx 47k 5% · 50k/60k`), and the `obs watch` dashboard along the bottom.*

[![A relay in the dashboard](images/relay.png)](images/relay.png)
*A relay: the dashboard shows the agent's relay count and last handoff, with the
relay events underneath.*

[![The merge-check table](images/merge-check.png){: .narrow}](images/merge-check.png)
*`obs merge-check`: every branch merged in a scratch worktree, with any files
changed outside a task's ownership, then the test result.*

## The tools it brings together

| Tool | What Observatory uses it for |
|---|---|
| **Claude Code** | Each agent is an ordinary interactive `claude` session. The splitter is a headless `claude -p` call with read-only tools. |
| **git worktrees** | Each agent gets its own checkout (`<repo>-obs-<name>`) on its own branch, so agents never share a working tree. The merge check uses one more, temporary, worktree. |
| **tmux** | One window holds every agent pane and the dashboard. Observatory types into panes with `tmux send-keys` to hand off, clear and resume agents. |
| **Hooks** | `UserPromptSubmit`, `Stop`, `SessionStart`, `Notification`, `PostToolUse` and `PostToolUseFailure` report each agent's state (busy, idle, waiting), its restarts, the files it rereads and the commands that keep failing. |
| **The status line** | Reports each agent's context size every few seconds, and shows it in the agent's own pane. |

Hooks and the status line both call one small entry point, `obs-probe`, which uses
only the standard library, finishes in a few tens of milliseconds and writes each
agent's state to `.obs/agents/<name>.json`.

## How you work in it

1. **Plan.** `obs plan "<goal>" --agents 3` asks Claude to split the goal and
   writes `.obs/plan.yaml`. The planner is asked for done-when checks that can
   pass inside each task's own worktree; `obs plan` then checks that no file is
   owned by two tasks and that dependencies exist and have no cycles. You read
   the table and edit the file if needed.
2. **Launch.** `obs launch` creates one worktree per task and writes the agent's
   brief (goal, owned files, read-only files, done-when check, the other agents
   and the agreed interfaces), a `STATUS.md` it keeps up to date, and the hook
   and status line settings. Then it opens tmux with every agent started on its
   brief.
3. **Watch.** The bottom pane runs `obs watch`: a table of every agent's state,
   context size, relays, last handoff and commits, plus the latest events. It
   also runs the relay and keeps the agents moving (below). Press `r` and an
   agent's number to force a relay, or run `obs relay <agent>`.
4. **Merge check.** `obs merge-check` merges every branch in dependency order in
   a scratch worktree, reports conflicts with their files, runs the tests, and
   reports files each branch changed outside its ownership. Nothing is pushed
   and no branch is changed. `obs stop` and `obs clean` close the session and
   remove the worktrees; the branches stay.

## How the agents fit in

**Independent sessions.** Agents do not talk to each other. Each is a separate
Claude Code session that knows, from its brief, what it owns, what the others own
and which interfaces they agreed on. A task that depends on another builds and
tests against that agreed interface, with a small stand-in where needed; the real
combination is checked by the merge check.

**Owned files.** The plan gives every file to at most one task. The agent's rules
say to edit only its own files and to write any change it needs elsewhere under
"Open questions" in `STATUS.md`. This is a rule in the prompt, not enforcement;
the merge check reports any file a branch changed outside its ownership.

**Steps and continue prompts.** Agents commit after each step and end their turn
instead of asking for confirmation. `obs watch` then types a short, tagged
"continue" prompt, unless `STATUS.md` says the task is done. Three continue
prompts in a row without a new commit mark the agent **needs you**, and a prompt
you type yourself pauses them until the agent's next commit.

**The relay.** When an agent's context has grown enough, `obs watch` waits until
it is idle and then:

1. *handoff*: asks it to commit and rewrite `STATUS.md` (done, half-done,
   decisions, the single next step);
2. *clear*: types `/clear`, which starts a fresh session in the same worktree;
3. *resume*: the fresh session reloads its brief and `STATUS.md` and continues
   with the next step.

Every relay prompt carries a tag such as `[obs-relay d79e]`, so Observatory can
tell its own prompts from yours. If you type during a relay, it stops.

**The adaptive policy.** The relay does not fire at one fixed number. In order:

1. never touch an agent that is busy or waiting for you;
2. never relay an agent already on its last step;
3. only relay after real work: context grown by at least `--min-growth`
   (default 60k tokens) since the last restart;
4. past `--hard` (default 220k), relay at the next idle;
5. past `--soft` (default 150k), relay only at a natural break, meaning the agent
   has just committed, or early if it is going in circles (the same file read 3
   times, or the same command failing 3 times);
6. otherwise, leave it alone.

## Results from the demo run

> **Lowered limits.** To make a relay happen within minutes on a small app, the
> demo used `--soft 50k --hard 60k --min-growth 15k` instead of the defaults
> (`150k / 220k / 60k`). **Planning used Opus** (`obs plan --model opus`) and **the
> three agents used Sonnet** (`obs launch --model sonnet`).

The demo app is a small notes web app (four modules, 8 tests). The goal: *"add three
things: in the store and API, tags, search with ranking, per-note revision
history with undo and redo endpoints, pinned and archived notes, and sorted,
paginated listing; export and import modules for Markdown and CSV export and
JSON import with validation; and a command-line tool with list, search, show,
history, undo, export and import commands."* The splitter gave three tasks:
`core` (store and API), `transfer` (export and import, depends on core) and `cli`
(depends on both).

| Measure | Result |
|---|---|
| Agents | 3 (`core`, `transfer`, `cli`), all working at the same time |
| Commits | 8 (core 3, transfer 2, cli 3) |
| Time from launch to last commit | 1 min 53 s |
| Continue prompts | 5, no agent stalled |
| Relays | 1, automatic |
| Merge check | all 3 branches merged, no conflicts, no files outside ownership |
| Tests on the merged code | **66 passed** (8 before the run) |
| Change on top of `main` | 14 files, +1,275 / −26 lines |

**The relay**, from `events.jsonl` (times from launch):

| Time | Event |
|---|---|
| 73.5 s | `relay_start` for `core`, reason `soft+commit`, at **56,784 tokens** |
| 80.5 s | `handoff_ok`: `STATUS.md` rewritten (1,417 bytes) |
| 80.8 s | `cleared`: a fresh session started |
| 82.6 s | `resumed`: the fresh session picked up the next step |
| 84.6 s | `relay_done` at **42,747 tokens** |

The whole relay took **11 seconds** and gave back 14,037 tokens. `core` then
finished its last step and committed it about 30 seconds later, and ended the run
at 52,275 tokens. The other two agents ended at 48,689 and 52,589 tokens without
needing a relay. The raw files are in [`demo-run/`](https://github.com/Igosain08/observatory/tree/main/docs/demo-run): the plan, every
event, each agent's final `STATUS.md` and the merge-check output.

### From an earlier run

These numbers come from an earlier run on the same app (goal: tags and search,
revision history with undo, and Markdown export; two agents, `notes-core` and
`md-export`, on Claude Code's default model, same lowered limits):

- **An automatic relay at the hard limit:** `notes-core` reached 60,773 tokens and
  went through handoff, clear and resume in 32 seconds, down to 42,055 tokens. The
  fresh session went straight to step 3 of 3 from `STATUS.md` and committed it 30
  seconds after the resume.
- **The end-to-end merge passed although neither agent could test the combined
  code alone.** `notes-core`'s `GET /export` route imports `md-export`'s module,
  which did not exist in `notes-core`'s worktree. Each agent tested against the
  agreed interface; the merge check was the first place the two met, and the full
  test suite passed on the merged code.
- **The "Outside owns" column flagged a planted conflict.** A throwaway branch
  `clash`, declared as owning only `notes/clash.py`, edited `notes/store.py`. The
  merge check reported it as conflicted on `notes/store.py`, listed that file
  under "Outside owns" with a warning, and still merged `md-export` after it.

The first attempt at this demo (in [`demo-run-attempt1/`](https://github.com/Igosain08/observatory/tree/main/docs/demo-run-attempt1))
produced no relay: its largest agent finished at 59,473 tokens, 527 under the
limit, and one agent stopped early (see Limitations).

## Does it help?

The demo shows the mechanism working. To test whether it actually saves time, we
gave the same task to two setups and graded the results on tests the agents
never saw. The hypotheses, the stop rule and the grading were written down in
[`PROTOCOL.md`](https://github.com/Igosain08/observatory/blob/main/eval/PROTOCOL.md)
before either run.

- **A, one agent:** one Sonnet agent works through the whole plan alone, relay
  off (`obs launch --no-relay`).
- **C, Observatory:** three Sonnet agents, one per task of the same plan, with
  the default relay limits (`150k / 220k / 60k`).

The plan was made once by Opus and frozen. A got its tasks merged into one, in
order. Both setups ran on Claude Code 2.1.304 (`claude-sonnet-5-5` agents), one
run each. The big task was then run a second time with every agent's auto-compact
window cut from 1M to 200k tokens, so that a single agent has to compact (see
[the 200k-window run](#the-200k-window-run)).

- **Small task:** a JSON Schema validator in Python, graded by 350 tests from the
  official [JSON-Schema-Test-Suite](https://github.com/json-schema-org/JSON-Schema-Test-Suite).
- **Big task:** a clone of jq 1.8 in pure Python, graded by 945 tests from
  [jq's own test files](https://github.com/jqlang/jq/tree/master/tests).

<figure class="eval-chart">
{% include eval-chart.svg %}
<figcaption>Hidden-test score of each run's code against time since launch. For
C, each point is all three branches merged as they stood at that moment; the
last orange point on the 1M big task is the integration fix. In the 200k panel,
C-2 is the run that failed on an Observatory bug and C-3 its rerun. Dashed lines
are reference points: answering "valid" to every small test, and the real jq
1.7.1 run through the same grader. Hover a point for its commit.</figcaption>
</figure>

### What happened

| Measure | Small A | Small C | Big A | Big C |
|---|---|---|---|---|
| Time to last commit | 1.5 min | 0.7 min | 20.3 min | 14.3 min |
| Final hidden-test score | 99.4% | 99.4% | 88.3% (834) | 87.8% (830) |
| Tokens (all agents) | 0.44M | 0.78M | 5.90M | 6.06M |
| Cost at API prices | $0.20 | $0.37 | $2.94 | $3.05 |
| Largest context of any agent | 52k | 48k | 244k | 156k |
| Relays | off | 0 | off | 1 |
| Merge check | – | clean | – | 2 of 49 examples failed |

Planning cost $0.20 (small) and $0.42 (big), once, shared by A and C.

On the big task, C's three branches merged scored **85.7% at 11.6 minutes**. At
that moment A had not committed anything yet. Its first commit, at 14 minutes,
scored 61.6%, and it passed 85.7% only with its last commit at 20.3 minutes.

The merged code failed 2 of the 49 visible examples. The failures were at the
seams between tasks that the plan had marked as risky. `core` added a type name
to an error message that `text`'s helper had already described, and `match` with
the `g` flag returned only the first match, because `core` and `regex-dates`
read the plan's interface for it differently. As the
protocol allows, one integration agent got the merged code and fixed both in
**59 seconds**. That time is part of C's 14.3 minutes, and its tokens are part of
C's count.

The relay fired once, on `core`, at 154,673 tokens just after a commit. Handoff,
clear and resume took 13 seconds and left 42,277 tokens. The fresh session read
`STATUS.md`, wrote the remaining tests and finished. A ran in one session up to
244k tokens with no compaction.

### Against the hypotheses

| Hypothesis (pre-registered) | Small | Big |
|---|---|---|
| **H1 time:** C reaches A's final score in at most 70% of A's time | **holds:** 43 s against 89 s (48%) | **fails:** C ended 4 tests below A, so it never reached A's score; it also took 70.6% of A's time |
| **H2 quality:** C's final score within 5 points of A's | holds (equal) | holds (−0.5 points) |
| **H3 price:** C's tokens relative to A's | 1.78× | 1.03× |
| **H4 size:** C's time advantage larger on the big task | | **fails:** 48% of A's time on small, 70.6% on big |

The decision rule says Observatory helps at a size only if H1 and H2 both hold.
By that rule **it helped on the small task and was not shown to help on the big
one**. The big run missed on score by 4 tests out of 945, and on time by 0.6
points (70.6% against a 70% limit). C's merged code was ahead from minute 9
until A's last commit, and C finished about six minutes sooner, but the rule was
fixed in advance and this is its verdict.

The prediction made before the big run also missed in two of three places. A's
peak context was 244k, just under the predicted 250k to 400k. At least one relay
fired in C, as predicted. Both scores landed above the predicted 50% to 85%, and
both beat the real jq 1.7.1 (81.7%), mostly on features the suite tests that 1.8
added.

### The 200k-window run

In the first big run no agent came close to filling its 1M-token window, so the
relay was barely tested. Before the second run we added `obs launch
--autocompact`, checked by hand that with `200k` Claude Code compacts on its own
at about 168k tokens, and wrote a new prediction into `PROTOCOL.md`. Then the same
frozen plan ran again with every agent at a 200k window. Everything else stayed
the same, including C's relay limits.

| Measure | A-2 (one agent) | C-3 (Observatory) |
|---|---|---|
| Time to last commit | 18.6 min | 17.1 min |
| Final hidden-test score | **87.5%** (827) | 86.2% (815) |
| Tokens / cost | 4.09M / $2.50 | 6.27M / $3.26 |
| Compactions | 1, at 167,740 tokens (down to 19,971) | 0 |
| Relays | off | 1, `core` at 165,423 tokens (down to 42,160 in 12 s) |
| Merge check | – | passed, no integration needed |

**The relay worked as designed and the single agent did not suffer for lacking
it.** `core` reached 165k right after a commit and the relay handed off a few
thousand tokens before Claude Code would have compacted. A compacted
once at 13.5 minutes and carried on: it finished sooner and cheaper than in the
1M run (compacting shrank the context every later call re-reads) and scored 0.8
points lower. Against A-2, C-3 fails H1 (12 tests short, at 92% of A's time),
holds H2 (−1.3 points) and used 1.53× the tokens. By the rule, **not shown to
help with a 200k window either.**

**The first try at this run, C-2, failed on an Observatory bug.** A test command
in `core` passed Claude Code's 120-second limit and was moved to the background.
When it ended, Claude Code delivered the notice as a queued prompt, which fires
the same hook as a typed prompt. Observatory took it for the user typing and
paused `core`'s continue prompts, so `core` sat idle after step 1 of 4. The
operator rules allowed no typing, so the run was stopped and kept as it was
(1.5%). The probe now ignores these notices, with a test, and C was run again as
C-3. C-2 counts against Observatory: it is the kind of failure a single agent
does not have.

The prediction for this run: A compacts (yes), C relays and compacts less than A
(yes), A takes longer than in the 1M run (no, it was faster), and H1 and H2 hold
(no).

### Limits of the evidence

- **One run per setup and size.** Agent runs vary: C took 14.3 minutes in one
  run and 17.1 in the next on the same plan. A gap of 4 or 12 tests or a few
  minutes could flip on a rerun. Nothing here is averaged or tested for
  significance.
- **Context ran short only in the 200k run.** With the default 1M window A never
  compacted. With 200k it compacted once and lost about one point, which is a
  single observation on one task: a longer task with several compactions could
  cost a single agent much more.
- **Short tasks.** The longest run took 20 minutes. The 4-hour cap was never
  close, and long, messy work on an existing codebase may behave differently.
- **One split.** Opus split each task once. A different split could change C's
  result in either direction. A is a plain single agent, not the best possible
  single-agent setup.
- **Imperfect graders.** The suites are the projects' own tests, used as they
  are, with two changes for jq: tests that need modules, `input`, `env` or `nan`
  were left out, and a `%%FAIL` test passes on any compile error.
- **Same conditions, our choices.** Both setups ran in Claude Code's auto mode on
  the same model and version. Every departure from the protocol is listed under
  its "Deviations".

### Raw data

Everything behind these numbers is on GitHub:
[results table](https://github.com/Igosain08/observatory/blob/main/docs/eval/results.md),
per-run folders for
[big A](https://github.com/Igosain08/observatory/tree/main/docs/eval/big/A-1),
[big C](https://github.com/Igosain08/observatory/tree/main/docs/eval/big/C-1),
the 200k runs
[A-2](https://github.com/Igosain08/observatory/tree/main/docs/eval/big/A-2),
[C-2](https://github.com/Igosain08/observatory/tree/main/docs/eval/big/C-2) and
[C-3](https://github.com/Igosain08/observatory/tree/main/docs/eval/big/C-3),
[small A](https://github.com/Igosain08/observatory/tree/main/docs/eval/small/A-1) and
[small C](https://github.com/Igosain08/observatory/tree/main/docs/eval/small/C-1)
(score over time, token use, every event, each agent's final `STATUS.md`), the
[frozen plans](https://github.com/Igosain08/observatory/tree/main/eval/plans) and
the [grading code](https://github.com/Igosain08/observatory/tree/main/eval).

## What building it taught us about Claude Code

Every platform fact was checked by hand before it was relied on; the full notes
are in [`platform-notes.md`](platform-notes.md).

- **Typing into a session works.** `tmux send-keys -l "<text>"` followed by
  `Enter` submits a prompt with no delay. Long prompts (over about 1,000
  characters) reach the `UserPromptSubmit` hook wrapped as pasted content, so
  Observatory recognises its prompts by a short tag, not by their full text.
- **`/clear` is a clean restart.** It fires `SessionStart` with `source: clear`
  and a new session id, and re-reads `CLAUDE.local.md` and the files it imports.
  That is what makes the relay possible: the brief and `STATUS.md` come back by
  themselves.
- **Some moments fire no hook.** Answering "No" to a permission prompt, or
  pressing Esc, fires nothing, so an agent can look busy or waiting long after it
  stopped. The dashboard marks such agents `needs you?` after 10 minutes.
- **The status line's `total_input_tokens` is the current context size**, not a
  running total, and a fresh session already holds about 40k tokens (system
  prompt and project files). Relay limits are best set in tokens of growth.
- **A failed Bash command fires only `PostToolUseFailure`**, never `PostToolUse`,
  so both must be hooked to count repeated failures.
- **Workspace trust is stored per repo, not per folder.** Each new worktree
  showed the "trust this folder" dialog, and accepting it recorded trust under
  the main repo's path. Observatory sets that (undocumented) field before
  launching, after backing up the config file.
- **`--strict-mcp-config` drops your MCP servers but not the built-in ones.**
  Agents started without the user's and claude.ai connectors, but the built-in
  browser server still loaded.
- **Agents that work straight through never go idle until the end.** The relay
  can only act on an idle agent, so with "don't stop between steps" it had
  nothing to act on. Ending the turn after each commit, with an automatic
  continue prompt, gave it a safe point at every commit.
- **Agents mark themselves done too early.** One agent reported its check as
  passing after step 1 of 2, because its tests passed. The rule now says to mark
  it only when every step is done, and `obs watch` ignores "passing" while
  `STATUS.md` still lists a next step.

## Limitations

- Claude Code only, macOS and Linux only, and tmux is required.
- The relay types into panes. If you are typing in a pane at the same moment, the
  relay aborts, but the two can still collide.
- The handoff is only as good as the agent's `STATUS.md`. A thin note loses
  context.
- File ownership is a rule in the prompt, not enforcement. An agent can still
  edit a file it does not own. The merge check reports it and catches the
  resulting conflicts.
- The splitter's plan needs a human review. It can split badly on unfamiliar
  code, and it may merge parts you hoped would be separate: in this demo it took
  a reworded goal to get three tasks.
- The relay acts only at idle moments. A small task can finish before any relay
  is due, and an agent that never pauses cannot be relayed until it does.
- Agents decide when they are "done". The first demo attempt had an agent mark
  its check as passing after step 1 of 2 and stop, with its README step undone
  ([details](https://github.com/Igosain08/observatory/blob/main/docs/demo-run-attempt1/NOTE.md)). The rule and `obs watch` now guard
  against this case, but the agent's own report is still what Observatory trusts.
- Workspace trust relies on an undocumented field in `~/.claude.json`, which a
  future Claude Code version could change.
- The demo run used lowered relay limits and a small app, so it shows the
  mechanism working, not how it behaves on a large codebase over hours. The
  comparison used the default limits, but on two short tasks, one run each (see
  "Does it help?").

## Future work

- Plan-time conflict warnings from `git log` co-change history.
- A cost column in the dashboard from the status line's `cost.total_cost_usd`.
- Relay limits per agent in `plan.yaml`.
- Spot stale `busy` or `waiting` agents sooner by checking the pane with
  `tmux capture-pane` for an empty input box.
- Keep `STATUS.md` after `obs clean`, so a re-launch on the same branch does not
  start from "Current step: start".
- Print the plan's done-when checks under the table, where narrow terminals
  squeeze them.

## Source

The code, the full design (`SPEC.md`) and the test suite are on GitHub:
**[github.com/Igosain08/observatory](https://github.com/Igosain08/observatory)**.
