# Observatory: build spec

Observatory is an agentic development environment for running several Claude Code
agents in parallel on one repository. It extends the basic "agents side by side,
each in its own git worktree" setup with two things:

1. **Splitter.** You give one goal. Observatory proposes a plan of two to four
   tasks, each with a branch and the files it owns. You edit and approve the plan,
   and Observatory launches one agent per task.
2. **Context relay.** Observatory watches how full each agent's context window is.
   When an idle agent's context passes its limits, it has the agent write a handoff
   note, clears the session, and restarts it from the note. Every agent keeps working in
   the early part of its context window, where agents perform best.

A third, smaller feature, **merge check**, merges all task branches in a scratch
worktree and runs the tests before anything is pushed.

This file is written for a coding agent to build from. Build one milestone per
session, in order. Commit after each milestone. If a platform fact below turns out
to be wrong on the installed version, stop and report it before working around it.

Supported agent: Claude Code only. Supported OS: macOS and Linux (tmux required).

## 1. How it looks

```text
tmux session "obs-<repo>"
┌──────────────────────────────┬──────────────────────────────┐
│ agent: api                   │ agent: ui                    │
│ (claude, interactive)        │ (claude, interactive)        │
│ ...                          │ ...                          │
│ api · ctx 84k 9% · 150k/220k │ ui · ctx 156k 16% · relaying │  <- status lines
├──────────────────────────────┴──────────────────────────────┤
│ obs watch                                                   │
│ AGENT  BRANCH    STATE    CTX        RELAYS  LAST HANDOFF   │
│ api    obs/api   busy     84k  9%    0       -              │
│ ui     obs/ui    relay    156k 16%   1       14:02 (ok)     │
│ docs   obs/docs  waiting  52k  6%    2       13:51 (ok)     │
└─────────────────────────────────────────────────────────────┘
```

Each agent is a normal interactive Claude Code session in its own tmux pane and its
own worktree. You can click into any pane and talk to that agent at any time. The
bottom pane runs `obs watch`, which is both the dashboard and the relay.

## 2. Platform facts

Checked against the Claude Code docs on 2026-12-07. Re-check each in Milestone 0.

### Status line (https://code.claude.com/docs/en/statusline)

- Configured with a `statusLine` object in a settings file:
  `{"type": "command", "command": "<shell command>", "refreshInterval": 5}`.
  `refreshInterval` (seconds, minimum 1) re-runs the command on a timer in addition
  to event-driven updates.
- The command receives JSON on stdin. Fields Observatory uses:
  - `session_id`
  - `cwd` and `workspace.current_dir`
  - `workspace.git_worktree`: the worktree name when inside a linked worktree
  - `context_window.used_percentage`: may be `null` early in a session. In a
    local session it is input tokens as a percentage of the auto-compact window
  - `context_window.total_input_tokens`, `context_window.context_window_size`
  - `cost.total_cost_usd`: resets to 0 when `/clear` starts a new session
- Whatever the command prints is shown at the bottom of the agent's pane.
- Updates are debounced at 300 ms. A slow script is cancelled when a new update
  arrives, so the script must be fast.

### Hooks (https://code.claude.com/docs/en/hooks)

- Configured under `hooks` in a settings file: event name, then matcher groups,
  then handlers `{"type": "command", "command": "..."}`.
- Command hooks receive JSON on stdin with common fields `session_id`,
  `transcript_path`, `cwd`, `hook_event_name`.
- Events Observatory uses:
  - `UserPromptSubmit`: a prompt was submitted. Includes `prompt`
  - `Stop`: Claude finished responding. Includes `last_assistant_message`
  - `SessionStart`: includes `source` (`startup`, `resume`, `clear`, `compact`, `fork`)

### Sessions and memory (https://code.claude.com/docs/en/memory)

- `CLAUDE.md` and `CLAUDE.local.md` load at session start. `@path` lines import
  other files.
- After `/clear`, launch-time instruction files are read again, so a fresh session
  in the same worktree reloads the agent's brief and status.
- `claude "<prompt>"` starts an interactive session with a first prompt.
- A session in a repo Claude Code does not trust yet first shows a "trust this
  folder" dialog. Trust is stored as `projects."<main repo root>".hasTrustDialogAccepted`
  in `~/.claude.json` (undocumented; seen in M3) and covers linked worktrees too.

### Background sessions (not used)

`claude agents --json` has no context-usage field, and there is no documented
shell command to send a message to a background session. Observatory therefore
runs interactive sessions in tmux panes and types into them with `tmux send-keys`.

### Headless calls (https://code.claude.com/docs/en/headless)

`claude -p "<prompt>" --output-format json` prints one JSON object whose `result`
field holds the final text.

### To confirm in Milestone 0

1. `statusLine` and `hooks` in a worktree's `.claude/settings.local.json` are
   honored by a session started in that worktree.
2. Environment variables set when launching `claude` reach hook and status line
   commands.
3. `used_percentage` is present and changes as the session grows.
4. `tmux send-keys -l "<text>"` followed by `tmux send-keys Enter` submits a prompt
   to Claude Code's input. Record any delay needed between the two.
5. Typing `/clear` the same way clears the session, a `SessionStart` hook fires
   with `source: clear`, and `CLAUDE.local.md` is reloaded.
6. `Stop` does not fire while Claude is waiting on a permission prompt.
7. Which flags let `claude -p` read files without prompting (for example
   `--allowedTools "Read,Glob,Grep"`), and its JSON output shape.
8. That `UserPromptSubmit`, `Stop` and `SessionStart` entries work with no
   `matcher` field, as written in section 6.

## 3. Files

### In the Observatory source repo

```text
pyproject.toml
README.md
SPEC.md
CLAUDE.md
NOTES.md
src/observatory/
  cli.py          # Typer app: plan, launch, watch, merge-check, stop, clean, doctor
  doctor.py       # obs doctor: tool versions, platform checks, --live claude -p check
  paths.py        # main repo root, .obs dir, worktree paths
  plan.py         # repo summary, splitter prompt, plan validation, plan.yaml
  launch.py       # worktrees, per-agent files, tmux layout
  tmux.py         # thin wrapper over tmux commands
  state.py        # read and write agent state files (stdlib only)
  probe.py        # obs-probe: status line and hook entry point (stdlib only)
  relay.py        # relay state machine
  watch.py        # dashboard plus relay loop
  merge.py        # merge-check
  templates/      # BRIEF.md, STATUS.md, claude-local.md (becomes CLAUDE.local.md)
tests/
docs/             # GitHub Pages site
demo/             # small demo repo used for screenshots, see Milestone 6
```

### In the target repo (the repo the agents work on)

```text
<repo>/                         # main worktree
  .obs/                         # excluded from git via .git/info/exclude
    plan.yaml
    limits.json                 # relay limits, written by obs watch at start
    agents/<name>.json          # live state per agent, written by obs-probe
    events.jsonl                # relay and launch events
<repo>-obs-<name>/              # one worktree per agent, sibling of the repo
  CLAUDE.local.md               # imports the brief and status
  .work/BRIEF.md
  .work/STATUS.md
  .work/obs.json                # {"agent": "<name>", "home": "<abs path to .obs>"}
  .claude/settings.local.json   # status line and hooks
```

`obs launch` adds `/.obs/`, `/.work/` and `/CLAUDE.local.md` to `.git/info/exclude`.
The leading slash anchors each line to the worktree root, so a nested file or
folder of the same name in the repo is never hidden. That file is shared by all
worktrees of the repo, so one edit covers every agent, and nothing is added to the
repo's tracked `.gitignore`. If `.claude/settings.local.json` is not already
excluded, add `/.claude/settings.local.json` too.

### plan.yaml

```yaml
goal: "Add CSV export with a download button and docs"
base: main
test_command: "uv run pytest -q"
tasks:
  - name: api
    branch: obs/api
    goal: "Add GET /export.csv that streams the current report as CSV"
    owns: ["src/api/export.py", "src/api/routes.py", "tests/api/test_export.py"]
    reads: ["src/core/report.py"]
    done_when: "tests/api/test_export.py passes"
    depends_on: []
  - name: ui
    branch: obs/ui
    goal: "Add an Export button that calls /export.csv"
    owns: ["web/src/components/ExportButton.tsx", "web/src/pages/Report.tsx"]
    reads: ["src/api/routes.py"]
    done_when: "the button renders and links to /export.csv"
    depends_on: ["api"]
warnings:
  - "ui depends on the route name chosen by api; agreed name is /export.csv"
```

`owns` entries are file paths or globs relative to the repo root.

### agents/<name>.json

Written atomically (write to a temp file, then rename):

```json
{
  "agent": "api",
  "session_id": "3f2a9c1e",
  "state": "idle",
  "state_at": "2026-12-08T14:02:11Z",
  "hook_at": "2026-12-08T14:02:11Z",
  "ctx_pct": 9,
  "ctx_tokens": 84210,
  "ctx_size": 1000000,
  "ctx_at": "2026-12-08T14:02:10Z",
  "tokens_base": 39406,
  "cleared_at": null,
  "last_prompt_tag": "3f9a",
  "last_prompt_at": "2026-12-08T14:01:50Z",
  "reads": {"src/api/routes.py": 2, "src/core/report.py": 1},
  "fails": {"uv run pytest -q tests/api": 1},
  "relay": {"phase": "none", "id": null, "since": null, "count": 1, "last": "2026-12-08T13:40:00Z", "last_ok": true}
}
```

`state` is `busy` (after `UserPromptSubmit`), `idle` (after `Stop`) or `waiting`
(after a `Notification` that Claude Code is waiting on a permission prompt or for
input). `hook_at` is the time of the last hook call of any kind; status line
updates do not change it. `ctx_tokens` and `ctx_size` are the status line's
`context_window.total_input_tokens` and `context_window.context_window_size`.
`tokens_base` is the first known `ctx_tokens` after startup or the last `/clear`.
`last_prompt_tag` is the id from the last prompt's `[obs-relay <id>]` tag, or
`null` when it had none. `reads` and `fails` are the counts from the
`PostToolUse` and `PostToolUseFailure` hooks since the last `/clear`.

### events.jsonl

One JSON object per line, appended with a single `write()` call:

```json
{"ts": "...", "agent": "api", "event": "relay_start", "id": "3f9a", "reason": "soft+commit", "tokens_before": 153418, "ctx_pct": 15}
{"ts": "...", "agent": "api", "event": "handoff_ok", "status_bytes": 1830}
{"ts": "...", "agent": "api", "event": "cleared"}
{"ts": "...", "agent": "api", "event": "resumed"}
{"ts": "...", "agent": "api", "event": "relay_done", "id": "3f9a", "tokens_before": 153418, "tokens_after": 41870}
```

`relay_done` is written at the first known `ctx_tokens` after the resume, since
the token count is unknown until the fresh session's first response.
`waiting` (with `kind`) is written when an agent starts waiting on a permission
prompt or a dialog (added in M7, so the comparison can count interventions).

## 4. Commands

| Command | What it does |
|---|---|
| `obs doctor` | Checks git, tmux, claude and their versions, and runs the Milestone 0 probes |
| `obs plan "<goal>" [--agents N] [--base BRANCH] [--test CMD] [--model M]` | Proposes a plan and writes `.obs/plan.yaml` |
| `obs launch [LIMITS] [--keep-mcp] [--model M] [--autocompact N] [--no-relay] [--no-continue]` | Creates worktrees and per-agent files, opens the tmux session, starts `obs watch` |
| `obs watch [LIMITS] [--no-relay] [--no-continue]` | Dashboard and relay loop. Runs in the bottom pane |
| `obs relay <agent>` | Forces a relay for one agent now |
| `obs merge-check [--keep]` | Merges all task branches in a scratch worktree and runs the tests |
| `obs stop` | Kills the tmux session. Worktrees and branches stay |
| `obs clean [--force]` | Removes the worktrees. Refuses if any has uncommitted changes, unless `--force`. Branches stay |
| `obs-probe statusline` / `obs-probe hook <event>` | Entry points called by Claude Code, not by people |

`LIMITS` are the relay policy's numbers from section 8, with these defaults:
`--min-growth 60k --soft 150k --hard 220k --repeat-reads 3 --repeat-fails 3`.
Token values accept a `k` suffix. `obs launch` passes its limits, `--no-relay` and
`--no-continue` on to `obs watch`.
`--model` is passed to `claude --model` (the planner's `claude -p` for `obs plan`,
every agent for `obs launch`); without it, claude's default model is used.
`--autocompact` (for example `200k`) is passed to every agent's `claude
--autocompact`, Claude Code's auto-compact window; without it, claude's default.

## 5. Splitter

### Repo summary

`obs plan` builds a short summary of the target repo to put in the prompt:

- the repo's `CLAUDE.md`, if present, truncated to 4,000 characters
- the file list from `git ls-files`, grouped by directory, truncated to 400 lines
  with a count of files omitted per directory
- the last 10 commit subjects

### The call

Run `claude -p` in the repo root with read-only tools allowed, so the planner can
open files it needs. Ask for JSON only, matching the `plan.yaml` structure, with
these instructions in the prompt:

- Split the goal into at most N tasks that can be built in parallel.
- Give each task a short lowercase name, a goal, the files it owns, the files it
  only reads, a concrete done-when check, and its dependencies.
- No file may be owned by two tasks. Shared files go in one task's `owns` and the
  others' `reads`, with a warning describing the agreed interface.
- Every task's done-when must be checkable inside that task's own worktree. A task
  that depends on another builds and tests against the agreed interface from the
  warnings, using a minimal stand-in where needed. The real integration is checked
  by merge-check (section 10).
- Prefer fewer, larger tasks over many small ones. If the goal cannot be split
  safely, return one task.

### Validation

Parse the JSON from `result`. If it does not parse, retry once with the parse error
in the prompt. Then check:

- names are unique, match `[a-z][a-z0-9-]{0,20}`, and the count is at most N
- every `depends_on` refers to another task, with no cycles
- expand `owns` against `git ls-files`. Paths that do not exist yet are allowed
  (new files). A file matched by two tasks' `owns` is an error
- the base branch exists

Write `plan.yaml`, print it as a table with any warnings and errors, and tell the
user to edit it if needed, then run `obs launch`. `obs launch` re-runs validation
and refuses to start while errors remain.

## 6. Launch

For each task, in plan order:

1. `git worktree add ../<repo>-obs-<name> -b <branch> <base>`. If the branch
   already exists, reuse it without `-b` and say so.
2. Write `.work/BRIEF.md` from the task: goal, owned files, read-only files, done
   when, dependencies, warnings, and an "Other agents" section listing every other
   task's name and owned files.
3. Write `.work/STATUS.md` from the template, with "Current step: start",
   "Next step: read the brief and plan the first step", "Last step: no" and
   "Done-when check: not passing yet".
4. Write `.work/obs.json` with the agent name and the absolute path of `.obs/`.
5. Write `CLAUDE.local.md`:

   ```markdown
   # You are agent "<name>" in an Observatory session
   @.work/BRIEF.md
   @.work/STATUS.md

   Rules:
   - Edit only the files listed under "Owns" in the brief. If you need a change in
     a file another agent owns, write it under "Open questions" in STATUS.md and
     carry on.
   - Commit your work on this branch at the end of each step. Then end your turn with
     a one-line summary. Do not ask for confirmation: Observatory will tell you to
     continue.
   - Only when every step is finished and the done-when check passes, set
     "Done-when check: passing" and "Current step: done" in STATUS.md. Passing tests
     after an early step do not count: keep going until all your steps are done.
   - If you are blocked, write the blocker under "Open questions" in STATUS.md,
     commit, and stop.
   - Keep STATUS.md current when asked to hand off.
   - When you start the last step of your task, set "Last step: yes" in STATUS.md.
   ```

6. Write `.claude/settings.local.json`, merging with any existing file:

   ```json
   {
     "statusLine": {"type": "command", "command": "obs-probe statusline", "refreshInterval": 5},
     "hooks": {
       "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "obs-probe hook prompt"}]}],
       "Stop": [{"hooks": [{"type": "command", "command": "obs-probe hook stop"}]}],
       "SessionStart": [{"hooks": [{"type": "command", "command": "obs-probe hook session-start"}]}],
       "Notification": [{"hooks": [{"type": "command", "command": "obs-probe hook notification"}]}],
       "PostToolUse": [{"hooks": [{"type": "command", "command": "obs-probe hook post-tool"}]}],
       "PostToolUseFailure": [{"hooks": [{"type": "command", "command": "obs-probe hook post-tool"}]}]
     }
   }
   ```

Then mark the main repo root as trusted in `~/.claude.json` (or
`$CLAUDE_CONFIG_DIR/.claude.json`) if it is not already, so the agents do not stop
at the trust dialog. First copy the file to `.claude.json.obs-backup` beside it,
and print the change made. Write the file atomically; running sessions also
rewrite it.

Then open tmux:

- `tmux new-session -d -s obs-<repo>` with one pane per agent and a bottom pane.
- In each agent pane: `cd <worktree> && OBS_AGENT=<name> OBS_HOME=<.obs path> claude --strict-mcp-config "[obs-relay start] Read your brief and STATUS.md, then plan and start the first step."`
  The `start` tag marks the first prompt as Observatory's, not the user's.
  `--strict-mcp-config` with no `--mcp-config` starts the agent without the user's
  MCP servers. `obs launch --keep-mcp` leaves the flag out.
- In the bottom pane: `obs watch <limits>`, with the limits `obs launch` was given.
- Tile the agent panes, keep the watch pane about 10 lines tall, and attach.

Record each pane's tmux pane id (`%n`) in `.obs/panes.json` so the relay can type
into the right pane.

To confirm in M3:

1. `claude --strict-mcp-config` starts a session with no MCP servers, and the status
   line and all six hooks still work in it. **Answered:** the user's and claude.ai
   servers do not load, built-in ones (`claude-in-chrome`) still do; status line and
   hooks work. See `docs/platform-notes.md`.

## 7. obs-probe

One entry point for every status line and hook call. It imports only the standard
library and must finish in under 100 ms.

It finds its agent from `OBS_AGENT` and `OBS_HOME`, falling back to walking up from
the working directory to find `.work/obs.json`. If neither is found, it prints
nothing and exits 0, so it is harmless in sessions Observatory did not start.

- `statusline`: read stdin, update `ctx_pct` (`used_percentage`), `ctx_tokens`
  (`total_input_tokens`), `ctx_size` (`context_window_size`), `ctx_at` and
  `session_id` in the agent's state file. If `tokens_base` is unknown and
  `ctx_tokens` is known, set `tokens_base` to it. Print one line:
  `<name> · ctx <tokens>k <pct>% · <soft>k/<hard>k`, or `relaying` while a relay
  is in progress. Limits come from `.obs/limits.json`; leave that part out if the
  file is missing. Treat a `null` `used_percentage` as unknown, not zero, and a
  `total_input_tokens` of 0 with a `null` percentage as unknown too.
- `hook prompt`: set `state: busy`. If the prompt contains `[obs-relay <id>]`
  anywhere (a substring match, since long prompts arrive wrapped in
  `<pasted_content>`), store the id as `last_prompt_tag`, otherwise store `null`.
  Store the time as `last_prompt_at`. The relay uses this to tell its own prompts
  from the user's.
- `hook stop`: set `state: idle`.
- `hook notification`: if `notification_type` is `permission_prompt` or
  `elicitation_dialog`, set `state: waiting`. If it is `idle_prompt` and `state`
  is `busy`, set `state: idle`. This was meant to cover an answer of "No" to a
  permission prompt, after which no `Stop` follows, but M1 found that no
  `idle_prompt` follows a "No" or an Esc interrupt (see below), so in practice it
  rarely fires. Never set `waiting` from `idle_prompt`:
  an agent sitting at its input box is `idle`, and marking it `waiting` would
  block its relay. Ignore other types.
- `hook post-tool` (for both `PostToolUse` and `PostToolUseFailure`): if `state`
  is `waiting`, set it to `busy` (the user answered the prompt and the tool ran).
  Then update the counts since the last clear:
  - a `Read` call adds 1 to `reads[<file_path>]`, with the path relative to the
    worktree;
  - a `Bash` call that failed adds 1 to `fails[<command>]`, keyed by the command
    text, trimmed and cut to 200 characters. A failed call arrives only as
    `PostToolUseFailure`, with the message in `error` and no `tool_response`.
- `hook session-start`: if `source` is `clear`, set `cleared_at`, reset
  `ctx_pct`, `ctx_tokens` and `tokens_base` to unknown, and empty `reads` and
  `fails`.

Every hook handler sets `hook_at`. Every handler exits 0, even on error, and logs
errors to `.obs/probe-errors.log`.

Confirmed in M1 (Claude Code 2.1.339, details in `docs/platform-notes.md`):

1. No hook of any kind fires after the user answers "No" to a permission prompt:
   no `Stop` and no `Notification`, including `idle_prompt`, over 4.5 minutes.
   The agent stays `waiting` until the user's next prompt. After an Esc
   interrupt, likewise nothing fires in 95 s, so the agent stays `busy`.
   `idle_prompt` does fire 60 s after a normal `Stop`, when the agent is already
   `idle`.
2. `total_input_tokens` is the current context size: it equalled the sum of the
   `current_usage` input fields at every update, and grew only from 39,138 to
   40,406 over six turns.
3. A failed `Bash` call fires only `PostToolUseFailure`, never `PostToolUse`. Its
   payload has `error` (for example `"Exit code 1\n..."`) and no `tool_response`.
   `hook post-tool` is registered for both events.

## 8. Context relay

`obs watch` polls every agent's state file once a second and runs this state
machine per agent.

| Phase | Enter when | Action | Leave when |
|---|---|---|---|
| `none` | default | none | state `idle` for at least 3 s, the last relay was more than 2 minutes ago, and the relay policy below says relay → `handoff` |
| `handoff` | above | Pick a new 4-hex-digit relay id, store it in `relay.id`, log `relay_start`. Type the handoff prompt into the pane. Record STATUS.md's modification time | the agent goes `busy` then `idle` again, and STATUS.md has changed → `clear`. Timeout of 5 minutes, or STATUS.md unchanged → `failed` |
| `clear` | handoff ok | Type `/clear` | `cleared_at` is newer than the phase start → `resume`. Timeout of 30 s → `failed` |
| `resume` | cleared | Type the resume prompt | the agent goes `busy` → `none`, increment `count`, record `last_ok: true`. Log `relay_done` once `ctx_tokens` is known |
| `failed` | any timeout | Show `needs you` in the dashboard and log the reason. Never clear an agent whose handoff failed | the user runs `obs relay <agent>` or resets it from the dashboard |

Typing into a pane: `tmux send-keys -t <pane> -l "<text>"`, wait the delay recorded
in Milestone 0, then `tmux send-keys -t <pane> Enter`.

### Relay policy

The relay decides whether to start from the agent's tokens rather than one
threshold. `T` is `ctx_tokens` and `B` is `tokens_base`, the tokens at the last
restart. Every number is a flag on `obs launch` and `obs watch` (section 4); the
defaults are shown. Rules apply in this order:

1. **Never act on a `busy` or `waiting` agent**, and never when `T` is unknown.
2. **Last step.** Do not relay if STATUS.md says "Last step: yes".
3. **Minimum work** (`--min-growth 60k`). Do not relay unless `T - B` is at least
   60k.
4. **Hard limit** (`--hard 220k`). If `T` is at least 220k, relay at the next
   idle, whatever else is true.
5. **Soft limit** (`--soft 150k`). If `T` is at least 150k, relay only when the
   agent has made a commit since the last check, or, as an early trigger, has read
   the same file at least 3 times (`--repeat-reads 3`, the largest value in
   `reads`) or had the same command fail at least 3 times (`--repeat-fails 3`, the
   largest value in `fails`) since the last restart. A check happens each time the
   agent goes from `busy` to `idle`: the relay keeps the branch head
   (`git rev-parse <branch>`) it saw at the previous check, and a commit since the
   last check means the head has moved.
6. Otherwise, do not relay.

`relay_start` records which rule fired as `reason` (`hard`, `soft+commit`,
`soft+reads` or `soft+fails`). `obs relay <agent>` skips rules 2 to 6 but still
waits until the agent is `idle`.

### Relay prompts

Every relay prompt starts with `[obs-relay <id>]`, using the relay's id, is one
line, and stays under 300 characters.

Handoff prompt:

> [obs-relay <id>] Context is filling up, so you will be restarted fresh. Finish or
> pause the current step and commit, then rewrite .work/STATUS.md in under 30
> lines: done, half-done, decisions, the single next step. Replace, do not append.
> Reply "handoff done".

Resume prompt:

> [obs-relay <id>] You were restarted with a fresh context. Your brief and
> STATUS.md are loaded above. Continue with the next step in STATUS.md.

Continue prompt:

> [obs-relay <id>] Continue with the next step in STATUS.md.

### Continue prompts

Agents end their turn after each step's commit instead of asking for
confirmation, so that the relay has an idle moment at every commit (added in M4:
with agents working straight through, they went idle only at the end, on their
last step, and no relay fired). `obs watch` then keeps them going:

- When an agent is `idle` for at least 3 s, its relay phase is `none`, it has had
  at least one prompt, and the relay policy does not relay it, type the continue
  prompt with a new id. The relay's 2-minute gap holds back relays only, not
  continue prompts. Log `continue` with the id and the count.
- Do not send it when STATUS.md says "Current step: done" or "Last step: yes", or
  "Done-when check: passing" while no steps remain. Steps remain if STATUS.md says
  "Last step: no" or names a "Next step" other than none, nothing, done, n/a or
  `-` (in the M6 demo an agent marked "passing" after step 1 of 2 and stopped).
- Leave at least 30 s between continue prompts to one agent.
- After 3 continue prompts in a row with no new commit on the branch, stop sending
  them, log `stalled`, and show `needs you` in the dashboard. A new commit on the
  branch clears it (`unstalled`).
- A prompt from the user (no `[obs-relay ...]` tag) pauses continue prompts for that
  agent until its next commit after that prompt: log `continue_paused`, then
  `continue_resumed` once the branch head moves. It also clears a stall.
- The tag tells the probe the prompt is not from the user.

Safety rules:

- Act only on agents whose state is `idle`, never on `busy` or `waiting`.
- A prompt without the relay's tag means the user typed. If `last_prompt_at` is
  newer than the relay's start and `last_prompt_tag` is not the relay's id, abort
  the relay, log it, and return to `none`.
- `--no-relay` turns off relays from the policy; continue prompts and `obs relay`
  still work. `--no-continue` turns off continue prompts; relays still work. With
  both, `obs watch` is the dashboard only. (Until M7 `--no-relay` also stopped
  continue prompts, which made a fair one-agent baseline impossible.)

## 9. Dashboard

`obs watch` shows a table refreshed every second with Rich:

| Column | Source |
|---|---|
| Agent, branch | plan.yaml |
| State | `busy`, `idle`, `waiting`, `needs you?`, `relaying`, `needs you` (also for a stalled agent, see "Continue prompts"). `needs you?` replaces `busy` or `waiting` when the agent has been in that state with no hook call of any kind (`hook_at`) for 10 minutes, for example after the user answered "No" to a permission prompt or pressed Esc, since no hook follows either. `needs you` (no question mark) means a failed relay |
| Ctx | `ctx_tokens` and `ctx_pct`, as `84k 9%`. Green under the soft limit, yellow under the hard limit, red at or above it |
| Relays | `relay.count` |
| Last handoff | time and ok or failed |
| Commits | `git rev-list --count <base>..<branch>` every 10 s |

Below the table, the last five lines of `events.jsonl`. Keys: `q` quits the
dashboard and relay without touching the agents, `r` then an agent number forces a
relay.

## 10. Merge check

1. `git worktree add <tmp>/obs-merge-check <base> --detach`.
2. Merge task branches in dependency order with `git merge --no-ff --no-edit`.
3. On a conflict, record the branch and the conflicting files from
   `git diff --name-only --diff-filter=U`, run `git merge --abort`, and continue
   with the next branch.
4. Run `test_command` from plan.yaml in the scratch worktree (10-minute timeout).
5. Print a table: branch, merged, conflicted or missing, files, files outside its
   owns, then the test result and the last 30 lines of output if it failed.
6. Remove the scratch worktree unless `--keep` was given or a step failed.

Also (added in M5):

- Before merging, compare the files each branch changed since base
  (`git diff --name-only <base>...<branch>`) with its `owns` globs. Show files
  outside its ownership in the table and as a warning. This never fails the check.
- A task whose branch does not exist yet is shown as `missing` and fails the check.
- Warn when an agent worktree has uncommitted changes: only commits are merged.
- The scratch merge commits use the identity `obs merge-check`.
- Exit 0 only when every branch merged and the tests passed (or there is no
  `test_command`).

Nothing is pushed and no branch is changed.

## 11. Stack

- Python 3.11 or later, managed with `uv`, installed with `uv tool install --editable .`
  so `obs` and `obs-probe` are on `PATH` for hooks and status lines.
- Typer, Rich and PyYAML for `obs`. `obs-probe` imports only the standard library.
- tmux called through `subprocess`, no tmux library.
- pytest for tests. Use a temporary git repo fixture for anything touching git.
- No other runtime dependencies without asking.

## 12. Milestones

Each milestone ends with passing tests and a commit.

### M0. Verify the platform

Build `obs doctor` and a debug mode of `obs-probe` that appends every raw payload to
`.obs/probe-debug.jsonl`. Then, by hand with the user's help, answer the eight items
under "To confirm" using a throwaway worktree and one tmux pane. Record answers,
sample payloads and the send-keys delay in `docs/platform-notes.md`.

Done when: every item has an answer or a stated fallback.

### M1. Probe and state

`obs-probe`, `state.py`, atomic state writes, the event log.

Done when: in one hand-started session with the settings file installed, the pane
shows the status line, the state file tracks `busy`, `idle` and `waiting` correctly,
`ctx_tokens` and `ctx_pct` rise as the session grows, a tagged prompt sets
`last_prompt_tag`, and `/clear` sets `cleared_at`. The "To confirm in M1" items in
section 7 are answered in `docs/platform-notes.md`. Unit tests cover the probe with
sample payloads from M0, including a `null` percentage. The `PostToolUse` counts
may be finished in M4.

### M2. Splitter

`obs plan`, the repo summary, validation.

Done when: on the demo repo, `obs plan "<goal>"` writes a valid plan of 2 to 3 tasks;
unit tests cover overlapping `owns`, unknown dependencies, cycles, and a bad name;
a fake planner is used in tests so they make no API calls.

### M3. Launch and tmux

`obs launch`, `obs stop`, `obs clean`, the tmux wrapper.

Done when: `obs launch` on the demo repo opens one pane per task plus the watch pane,
each agent starts reading its brief, `git status` in each worktree is clean apart
from the agent's own work, and `obs clean` removes the worktrees.

### M4. Relay and dashboard

`relay.py`, `watch.py`, `obs relay`.

For the test run, use small limits so relays happen within minutes:
`--soft 50k --hard 60k --min-growth 15k`.

Done when: with those limits on the demo repo, an agent goes through handoff,
clear and resume on its own, STATUS.md is updated, the agent continues the same
work afterwards, the dashboard shows the relay, and `events.jsonl` has the tokens
before and after it. Unit tests drive the state machine with fake state files and
a fake tmux, covering every transition and timeout, each rule of the relay policy,
and the user-typed abort.

If the `PostToolUse` counts from section 7 are not done by the end of M4, drop the
early trigger from the soft limit and say so in NOTES.md.

### M5. Merge check

Done when: on the demo repo, two branches that merge cleanly pass, and a planted
conflict is reported with its file and the remaining branches still merge.

### M6. Demo and site

- `demo/`: a small Python web app with a few modules and tests, used for the demo
  run and screenshots. Keep it small enough that agents finish a task in minutes.
- A real run: one goal, three agents, at least one relay, a merge check. Save
  screenshots and the `events.jsonl` from the run.
- `docs/index.md` for GitHub Pages covering: what Observatory is and the problem it
  solves; what the environment looks like (screenshots); what tools it brings
  together (Claude Code, git worktrees, tmux, hooks, the status line); how you work
  in it (plan, launch, watch, merge check); how the agents fit in (independent
  sessions, owned files, the relay); and the limitations below. Link the repo.

Done when: the Pages URL loads with screenshots, and `submission.txt` has
`option: ade`, `repo:` and `page:` lines.

### M7. Comparison: tooling and small run

Does Observatory beat one agent on the same goal? The task is a JSON Schema
(draft 2020-12) validator, graded by the official JSON-Schema-Test-Suite, which
is cloned outside every repo at a pinned commit and never shown to the agents.
The rules for the runs are in `eval/PROTOCOL.md`.

- The `--no-relay` / `--no-continue` split above.
- `eval/` (standard library only, tested on fixture data, no API calls):
  `setup.py` makes a fresh run repo from `eval/starter/` and a frozen plan;
  `grade.py` scores a checkout against the hidden suite for a size's scope;
  `usage.py` sums tokens from the run's transcripts, every session included;
  `timeline.py` scores every commit (for C, each branch's last commit before t,
  merged); `report.py` writes the results table and CSV.
- `eval/starter/`: the validator stub, about 10 visible example cases and a
  tiny runner, and a scope README per size.
- `eval/PROTOCOL.md`: hypotheses, decision rule, conditions, operator rules,
  stop rule and integration rule. Committed before the first run.
- The small run: condition A (one Sonnet agent, the frozen Opus plan merged into
  one task, `--no-relay`) and condition C (three Sonnet agents, the same plan,
  default limits), one run each, graded and reported.

Done when: the eval tests pass; PROTOCOL.md was committed before the first run;
both small runs are graded and reported with time, score, tokens, interventions
and peak context per agent; and the big run's task and predicted peak context,
chosen from the small run's context growth, are committed to PROTOCOL.md.

(After the small run: the JSON Schema task proved far too small to reach the
target context, so the big run is a jq clone graded by jq's own tests, with its
own starter, examples and grader. See eval/PROTOCOL.md.)

### M8. Comparison: big run and page section

The big run (A, then C) on the jq task committed in M7, with no re-sizing
afterwards. Then a "Does it help?" section on the Pages site: the pre-registered
hypotheses, what happened, a score-over-time chart, the limits of the evidence,
and links to the raw data on GitHub.

Done when: the big run is graded and reported in `docs/eval/`, and the section
is live on Pages.

### M9. Comparison: the 200k-window run

The agents in M8 had a 1M-token window, so no context ran short and the relay was
barely tested. M9 reruns the frozen jq plan (A, then C) with every agent's
auto-compact window at 200k (`obs launch --autocompact 200k`), so a single agent
must compact. The prediction is added to `eval/PROTOCOL.md` and committed before
the run. The page section and chart gain the new runs.

Done when: both runs are graded and reported in `docs/eval/`, and the page section
shows them.

### Stretch, only after M6

- Plan-time conflict warnings from `git log` co-change history.
- A cost column from `cost.total_cost_usd`.
- Relay limits per agent in plan.yaml.

## 13. Limitations to state on the site

- Claude Code only, macOS and Linux only, and tmux is required.
- The relay types into panes. If you are typing in a pane at the same moment, the
  relay aborts, but the two can still collide.
- The handoff is only as good as the agent's STATUS.md. A thin note loses context.
- File ownership is a rule in the prompt, not enforcement. An agent can still edit a
  file it does not own. Merge check catches the resulting conflicts.
- The splitter's plan needs a human review. It can split badly on unfamiliar code.

## 14. Out of scope

Background sessions, agents other than Claude Code, Windows, a web dashboard,
automatic merging or pushing, and enforcing file ownership with hooks.
