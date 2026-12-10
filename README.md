# Observatory

[![tests](https://github.com/Igosain08/observatory/actions/workflows/tests.yml/badge.svg)](https://github.com/Igosain08/observatory/actions/workflows/tests.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![macOS | Linux](https://img.shields.io/badge/os-macOS%20%7C%20Linux-lightgrey)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Run several Claude Code agents in parallel on one repo, keep each one's context
fresh, and check that their branches merge.**

You give `obs` a goal. It splits the goal into tasks that own separate files,
starts one Claude Code agent per task in its own git worktree, and shows them all
in one tmux window with a live dashboard. When an agent's context fills up, it
hands off, clears and resumes the agent without losing its place. At the end it
merges every branch in a scratch worktree and runs your tests.

![Three agents and the obs watch dashboard in one tmux window](docs/images/tmux.png)

**[Project page](https://igosain08.github.io/observatory/)** ·
[Design (SPEC.md)](SPEC.md) · [Platform notes](docs/platform-notes.md) ·
[Demo run](docs/demo-run/) · [Comparison results](docs/eval/)

---

## Contents

- [Why](#why)
- [Features](#features)
- [Requirements](#requirements)
- [Install](#install)
- [Quick start: try it on the demo app](#quick-start-try-it-on-the-demo-app)
- [Using it on your own repo](#using-it-on-your-own-repo)
- [Commands](#commands)
- [The context relay](#the-context-relay)
- [What Observatory changes on your machine](#what-observatory-changes-on-your-machine)
- [Does it help?](#does-it-help)
- [Limitations](#limitations)
- [Development](#development)
- [Project layout](#project-layout)
- [License](#license)

## Why

Running several Claude Code sessions by hand on one repo goes wrong in
predictable ways:

| Problem | What Observatory does |
|---|---|
| Two agents edit the same file, or their branches stop merging | Each task owns its files, and each agent works in its own worktree on its own branch |
| You lose track of which agent is waiting, busy or nearly out of context | One tmux window: a pane per agent plus a dashboard with state, context size, relays and commits |
| Long sessions degrade as the context fills | An automatic **relay**: the agent writes a handoff, gets `/clear`ed, and a fresh session picks up from it |
| Each branch passes alone, but nobody tests the combination | `obs merge-check` merges every branch in dependency order and runs the tests |

## Features

- **Splitter.** `obs plan` asks Claude to split a goal into tasks, each with the files
  it owns, the files it only reads, its dependencies, a done-when check and the
  interfaces it shares with the others. The plan is validated (no file owned
  twice, no unknown or circular dependencies) and saved as editable YAML.
- **Isolated agents.** One interactive `claude` session per task, each in a worktree
  `<repo>-obs-<task>` on branch `obs/<task>`, with a brief and a `STATUS.md` it
  keeps up to date.
- **Live dashboard.** `obs watch` shows every agent's state (busy, idle, waiting,
  needs you), context size, relays, last handoff and commits, plus an event log.
  Hooks and the status line feed it; nothing polls the agents.
- **Context relay with an adaptive policy.** It relays at natural breaks (just after
  a commit) once the context passes a soft limit, at the next idle past a hard
  limit, or early if the agent is going in circles.
- **Keeps agents moving.** Agents commit each step and end their turn; `obs watch`
  sends a tagged "continue" until the task is done. An agent that gets three
  continues without committing is marked **needs you**.
- **You stay in control.** Type in any pane at any time: a prompt you type pauses
  the automatic continues, and typing during a relay aborts it.
- **Merge check.** Merges every branch in a throwaway worktree, reports conflicts
  with their files, flags files a branch changed outside its ownership, and runs
  the tests. Nothing is pushed and no branch is moved.

## Requirements

- macOS or Linux
- Python 3.11 or later and [uv](https://docs.astral.sh/uv/)
- git
- tmux
- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview), logged in
  (`claude` on your `PATH`)

## Install

```sh
git clone https://github.com/Igosain08/observatory.git
cd observatory
uv tool install --editable .
obs doctor
```

`uv tool install` puts two commands on your `PATH`: `obs`, and `obs-probe`, which the
agents' hooks and status lines call. `obs doctor` checks git, tmux, `claude` and
`obs-probe`, and runs the probe on sample hook payloads. Add `--live` to also make a
real `claude -p` call.

## Quick start: try it on the demo app

The repo includes a small notes web app for trying Observatory out. The script
copies it into a standalone git repo, outside this one:

```sh
demo/make-repo.sh ~/projects/obs-demo
cd ~/projects/obs-demo

obs plan "add tags and search to the store and API, and a Markdown export module" --agents 2
obs launch          # opens tmux: one pane per agent, the dashboard at the bottom
```

Watch the agents work. When every agent shows `idle` and its `STATUS.md` says it is
done, detach from tmux (`Ctrl-b d`) and run:

```sh
obs merge-check     # merge every branch in a scratch worktree and run the tests
obs stop            # close the tmux session
obs clean           # remove the worktrees; the obs/* branches stay
```

To see a relay within a few minutes on an app this small, launch with lowered
limits: `obs launch --soft 50k --hard 60k --min-growth 15k`. That is what the
[demo run](docs/demo-run/) on the project page used.

## Using it on your own repo

1. **Start clean.** Commit or stash your work. Agents branch from the base branch
   (default: your current branch).
2. **Plan.** From the repo root:

   ```sh
   obs plan "<one-sentence goal>" --agents 3 --test "pytest -q"
   ```

   Read the table. If a task looks wrong, edit `.obs/plan.yaml` (owned files,
   done-when checks, dependencies) and check it again with `obs launch`, which
   refuses a plan with errors. Each done-when check should be something the agent
   can verify inside its own worktree.
3. **Launch.** `obs launch`. Use `--model sonnet` (or any model name) to pick the
   agents' model, and the [relay limits](#the-context-relay) to tune when relays happen.
4. **Watch.** The bottom pane is the dashboard. Press `r` and an agent's number to
   force a relay. `q` quits the dashboard: the agents keep running, but relays and
   continue prompts stop until you run `obs watch` again in that pane. Move between
   panes with `Ctrl-b` and an arrow key to talk to an agent directly.
5. **Merge check.** `obs merge-check` once the agents are done. On a failure the
   scratch worktree is kept, and its path is printed so you can look inside.
6. **Merge for real.** Observatory never merges into your branches. Merge the
   `obs/*` branches yourself, in the order `obs merge-check` used.
7. **Clean up.** `obs stop`, then `obs clean`.

> **Permissions.** Agents run with your own Claude Code permission settings. An
> agent that stops at a permission prompt shows as `waiting` until you answer it
> in its pane. Allowing the commands your project needs (tests, git commit)
> beforehand keeps the agents moving.

## Commands

| Command | What it does |
|---|---|
| `obs plan GOAL` | Split `GOAL` into tasks and write `.obs/plan.yaml`. Options: `--agents/-n` (max tasks, 1–8, default 3), `--base`, `--test`, `--model` |
| `obs launch` | Create the worktrees and agent files, then open the tmux session. Options: the relay limits below, `--model`, `--keep-mcp`, `--no-relay`, `--no-continue` |
| `obs watch` | The dashboard and relay loop (started by `obs launch` in the bottom pane). `--no-relay` turns off relays, `--no-continue` turns off continue prompts |
| `obs relay AGENT` | Force a relay for `AGENT` at its next idle |
| `obs stop` | Kill the tmux session. Worktrees and branches stay |
| `obs clean` | Remove the agent worktrees (refuses while the session runs). `--force` removes them even with uncommitted changes. Branches stay |
| `obs merge-check` | Merge all task branches in a scratch worktree and run the tests. `--keep` keeps the scratch worktree. Exits 1 on any failure |
| `obs doctor` | Check the tools Observatory needs. `--live` adds a real `claude -p` call |

Run any command with `--help` for details.

## The context relay

When an agent's context has grown enough, `obs watch` waits for it to be idle,
then:

1. **Handoff:** asks the agent to commit and rewrite `STATUS.md` (done, half-done,
   decisions, the single next step).
2. **Clear:** types `/clear`, which starts a fresh session in the same worktree.
3. **Resume:** the fresh session loads its brief and `STATUS.md` again and continues
   with the next step.

Every prompt Observatory types carries a tag such as `[obs-relay d79e]`, so it can
tell its own prompts from yours.

**When it relays**, checked in order:

1. Never while the agent is busy or waiting for you.
2. Never when the agent is on its last step.
3. Only once the context has grown by `--min-growth` since the last restart.
4. Past `--hard`: at the next idle.
5. Past `--soft`: right after a commit, or early if the agent is going in circles
   (one file read `--repeat-reads` times, or one command failing `--repeat-fails`
   times).
6. Otherwise, not at all.

| Option | Default | Meaning |
|---|---|---|
| `--min-growth` | `60k` | Context growth since the last restart before any relay |
| `--soft` | `150k` | Past this, relay after a commit or a loop |
| `--hard` | `220k` | Past this, relay at the next idle |
| `--repeat-reads` | `3` | Reads of one file that count as a loop |
| `--repeat-fails` | `3` | Failures of one command that count as a loop |

Token values accept a `k` suffix (`150k`). A fresh Claude Code session already holds
about 40k tokens, so `--min-growth` matters more than it may seem.

## What Observatory changes on your machine

Observatory is designed so you can see and undo everything it does.

**In your repo**
- `.obs/`: the plan, each agent's state, `events.jsonl` and the tmux pane map.
- `.git/info/exclude` gets `/.obs/`, `/.work/`, `/CLAUDE.local.md` and
  `/.claude/settings.local.json`, so none of these are ever committed.
- One branch `obs/<task>` per task. `obs clean` keeps them; delete them with
  `git branch -D` when you are done.

**Beside your repo**
- One worktree per task, `<repo>-obs-<task>`, each containing `.work/BRIEF.md`,
  `.work/STATUS.md`, `CLAUDE.local.md` (the agent's rules) and
  `.claude/settings.local.json` (hooks and status line). `obs clean` removes them.

**In `~/.claude.json`**
- New worktrees would each show Claude Code's "trust this folder" dialog and block
  the agents. `obs launch` marks your repo as trusted
  (`projects.<repo>.hasTrustDialogAccepted`), which covers its worktrees. It copies
  the file to `~/.claude.json.obs-backup` first and prints the change it made.

**Agents' MCP servers**
- Agents start with `claude --strict-mcp-config`, so your own MCP servers do not
  load in them. Pass `--keep-mcp` to `obs launch` to allow them.

**Never**
- Observatory never pushes, never merges into your branches and never deletes a
  branch. `obs merge-check` works in a temporary detached worktree, and its merge
  commits use their own identity (`obs merge-check`), not yours.

## Does it help?

We gave the same task to one agent working alone (A) and to Observatory with three
agents (C), and graded the code on hidden tests the agents never saw. The rules were
fixed in [eval/PROTOCOL.md](eval/PROTOCOL.md) before either run. One run each:

| Task (hidden tests) | A: one agent | C: Observatory |
|---|---|---|
| JSON Schema validator (350) | 1.5 min, 99.4%, $0.20 | **0.7 min**, 99.4%, $0.37 |
| jq clone in Python (945) | 20.3 min, 88.3%, $2.94 | **14.3 min**, 87.8%, $3.05 |
| jq clone, 200k context window | 18.6 min, 87.5%, $2.50 | 17.1 min, 86.2%, $3.26 |

By the pre-registered rule, Observatory helped on the small task. On the big one it
finished six minutes sooner but ended 4 tests short of A's score, so the rule says
"not shown". With a 1M window no context ran short, so the big task was run again
at 200k: the relay fired just before Claude Code would have compacted, but the
single agent compacted once and lost almost nothing, so again "not shown". The
first try at that run failed on an Observatory bug, since fixed. Details, a score-over-time
chart and the limits of the evidence are on the
[project page](https://igosain08.github.io/observatory/#does-it-help); the raw data
is in [docs/eval/](docs/eval/).

## Limitations

- Claude Code only, macOS and Linux only, and tmux is required.
- The relay types into panes. Typing in a pane at the same moment aborts the relay,
  but the two can still collide.
- A relay is only as good as the agent's `STATUS.md`.
- File ownership is a rule in the agent's prompt, not enforcement. `obs merge-check`
  reports any file a branch changed outside its ownership.
- Agents decide when they are done, and the plan needs your review: the splitter
  can split badly on unfamiliar code.
- Workspace trust relies on an undocumented field in `~/.claude.json`, which a
  future Claude Code version could change.

More, with examples from the demo runs, on the
[project page](https://igosain08.github.io/observatory/#limitations).

## Development

```sh
uv sync                  # create .venv with the dev tools
uv run pytest -q         # 246 tests; no real API calls, git tests use temp repos
uv run ruff check .      # lint
```

`obs-probe` (`src/observatory/probe.py`) runs on every hook and status-line refresh,
so it uses only the standard library and must stay fast. It and `state.py` must
never import Typer, Rich or PyYAML, and every probe handler exits 0, even on error,
so a broken probe never blocks an agent.

The full design is in [SPEC.md](SPEC.md). Facts about Claude Code that the design
relies on were checked by hand and are recorded, with how each was checked, in
[docs/platform-notes.md](docs/platform-notes.md).

## Project layout

```
src/observatory/
  cli.py          obs commands (Typer)
  plan.py         the splitter: prompt, parsing and validation
  launch.py       worktrees, agent files, trust, tmux layout; stop and clean
  tmux.py         thin wrapper around the tmux CLI
  watch.py        the dashboard and the main loop
  relay.py        relay policy, phases, continue prompts and stall detection
  merge.py        obs merge-check
  probe.py        obs-probe: hook and status-line handler (standard library only)
  state.py        per-agent state files with locking (standard library only)
  paths.py        repo, worktree and git helpers
  doctor.py       obs doctor
  templates/      the agent brief, STATUS.md and agent rules
tests/            pytest suite, with real hook payloads in tests/payloads/
demo/             the demo notes app and make-repo.sh
eval/             the comparison: protocol, starters, frozen plans, graders, report
docs/             the project page, screenshots, demo runs, eval results, platform notes
SPEC.md           the design
```

This project was itself built with Claude Code, one milestone per session.
`CLAUDE.md` holds the instructions it followed and `NOTES.md` the notes carried
between sessions.

## License

[MIT](LICENSE)
