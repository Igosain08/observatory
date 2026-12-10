# Platform notes (Milestone 0)

Checked on 2026-12-07 with Claude Code 2.1.337, tmux 3.8, git 2.56.0, macOS.

Method: a throwaway worktree (`../observatory-obs-m0test`) holding the exact
`.claude/settings.local.json` from SPEC.md section 6, a `.work/obs.json`, and a
`CLAUDE.local.md` that imports `.work/STATUS.md`. One tmux pane ran
`env OBS_AGENT=m0 OBS_HOME=<repo>/.obs OBS_PROBE_DEBUG=1 claude --permission-mode default`.
Prompts were typed with `tmux send-keys`, and every probe call was logged to
`.obs/probe-debug.jsonl`.

The docs pages cited in SPEC.md section 2 were re-read the same day. None of the
facts there were wrong. Additions are noted below.

## Answers

| # | Question | Answer |
|---|---|---|
| 1 | Worktree `.claude/settings.local.json` honored? | **Yes.** The status line showed `m0 · ctx ?` at startup, and all three hooks fired. `refreshInterval: 5` re-ran the status line every 5 s while idle. |
| 2 | Launch env vars reach hooks and status line? | **Yes.** Every call saw `OBS_AGENT` and `OBS_HOME` (`found_via: env`). The docs confirm hook processes inherit the parent environment, except `OTEL_*` exporter variables. |
| 3 | `used_percentage` present and changing? | **Yes.** It is `null` until the first response. After that it is an integer: 10 → 13 after reading SPEC.md. It is a percentage of the auto-compact window, not of `context_window_size` (39,406 tokens showed as 10% with a 1,000,000 window). **An empty session already sits at about 10%** (system prompt plus CLAUDE.md files). |
| 4 | `send-keys -l` then `send-keys Enter` submits? Delay? | **Yes, with no delay needed.** This held for a short prompt, a 1,723-character prompt, and a prompt with an embedded newline (the newline did not submit early). **Caveat:** long input is treated partly as a paste; see "Prompt text in `UserPromptSubmit`" below. |
| 5 | `/clear` the same way: clears, `SessionStart` `source: clear`, `CLAUDE.local.md` reloaded? | **Yes to all three.** It fires a new `session_id`. Afterwards `used_percentage` is back to `null` and `cost.total_cost_usd` to 0. The code word in STATUS.md was changed before `/clear`, and the fresh session reported the new word without tools, so the imported file was re-read. `/clear` itself fires **no** `UserPromptSubmit`. |
| 6 | `Stop` does not fire while waiting on a permission prompt? | **Confirmed.** It waited 17 s at the prompt; only `UserPromptSubmit` had fired. **However, answering "No" counts as an interrupt, and no `Stop` fires then either** (the docs: Stop "does not run if the stoppage occurred due to a user interrupt"). An Esc interrupt was not tested, but the docs say the same. |
| 7 | `claude -p` flags and JSON shape | `claude -p "<prompt>" --output-format json --allowedTools "Read,Glob,Grep"` listed and read files with no prompts and `permission_denials: []`. Output is one JSON object; see below. `obs doctor --live` re-checks this. |
| 8 | Hooks with no `matcher` field work? | **Yes**, for `UserPromptSubmit`, `Stop` and `SessionStart`. The docs say a missing matcher means "match all". For `UserPromptSubmit` and `Stop` a matcher is ignored. For `SessionStart` it filters on `source`, so keep it absent. |

## Fallbacks and consequences for later milestones

- **`busy` can go stale (item 6).** A denied permission fires no `Stop` (and by
  the docs, neither does an Esc interrupt), so the agent stays `busy` until its next prompt. For M1/M4, the relay
  should not wait on `idle` forever. Options:
  (a) treat `busy` with no probe update for N minutes as stuck and show it on the
  dashboard;
  (b) check the pane with `tmux capture-pane` for the empty `❯` input box;
  (c) add a `Notification` hook (`notification_type: permission_prompt`, which
  fires after about 6 s) or a `PermissionRequest` hook to mark `waiting`.
  Proposed: (a) plus (c).
- **Prompt text in `UserPromptSubmit` (item 4).** A 1,723-character prompt sent
  with `send-keys -l` arrived as
  `"\n\n<pasted_content id=\"1491\">\n<first ~1020 chars>\n</pasted_content id=\"1491\">\n\n<rest>"`.
  A SHA-1 of the text we sent will not match the hook's `prompt` for long prompts.
  Fallback: keep relay prompts short and on one line ("Read .work/HANDOFF.md and
  follow it"), and include a nonce such as `[obs-relay 3f9a]` so the probe can
  recognise its own prompts by substring, not by whole-text hash. Short prompts
  (three tested, all under 100 characters, one with a newline) arrived verbatim.
- **Threshold headroom (item 3).** A fresh session starts at about 10%, so a relay
  threshold of 50% gives about 40 points of real work per session.

## Sample payloads

Trimmed. Home paths are shortened to `~`. Debug-log wrapper fields are omitted
(`ts`, `cmd`, `event`, `agent`, `found_via`, `cwd`, `env`).

`SessionStart` (startup):

```json
{
  "session_id": "<session-id>",
  "transcript_path": "~/.claude/projects/<project-slug>/<session-id>.jsonl",
  "cwd": "~/…/observatory-obs-m0test",
  "scratchpad_dir": "/private/tmp/…/scratchpad",
  "hook_event_name": "SessionStart",
  "source": "startup",
  "model": "claude-opus-5-5"
}
```

`SessionStart` after `/clear` has the same fields, with `"source": "clear"`, a new
`session_id` and no `model`.

`UserPromptSubmit`:

```json
{
  "session_id": "ae31b7c9-…",
  "transcript_path": "…",
  "cwd": "…",
  "scratchpad_dir": "…",
  "prompt_id": "<prompt-id>",
  "permission_mode": "default",
  "hook_event_name": "UserPromptSubmit",
  "prompt": "Without using any tools, what is the code word in your instructions? Reply with just the word."
}
```

`Stop`:

```json
{
  "session_id": "ae31b7c9-…",
  "transcript_path": "…",
  "cwd": "…",
  "scratchpad_dir": "…",
  "prompt_id": "<prompt-id>",
  "permission_mode": "default",
  "effort": {"level": "high"},
  "hook_event_name": "Stop",
  "stop_hook_active": false,
  "last_assistant_message": "CRIMSON",
  "background_tasks": [],
  "session_crons": []
}
```

Status line, after the first response (`prompt_cache`, `rate_limits`,
`output_style`, `thinking`, `fast_mode` and `workspace.repo` omitted):

```json
{
  "session_id": "ae31b7c9-…",
  "transcript_path": "…",
  "cwd": "~/…/observatory-obs-m0test",
  "prompt_id": "3ffa1adf-…",
  "session_name": "Code word in instructions",
  "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"},
  "workspace": {
    "current_dir": "~/…/observatory-obs-m0test",
    "project_dir": "~/…/observatory-obs-m0test",
    "added_dirs": [],
    "git_worktree": "observatory-obs-m0test"
  },
  "version": "2.1.337",
  "cost": {
    "total_cost_usd": 0.1536,
    "total_duration_ms": 15452,
    "total_api_duration_ms": 1057,
    "total_lines_added": 0,
    "total_lines_removed": 0
  },
  "context_window": {
    "total_input_tokens": 39406,
    "total_output_tokens": 8,
    "context_window_size": 1000000,
    "current_usage": {
      "input_tokens": 2,
      "output_tokens": 8,
      "cache_creation_input_tokens": 18641,
      "cache_read_input_tokens": 20763
    },
    "used_percentage": 10,
    "remaining_percentage": 90
  },
  "exceeds_200k_tokens": false
}
```

Before the first response (and right after `/clear`), `context_window` is:

```json
{"total_input_tokens": 0, "total_output_tokens": 0, "context_window_size": 1000000,
 "current_usage": null, "used_percentage": null, "remaining_percentage": null}
```

`claude -p --output-format json` top-level keys (2.1.337): `api_error_status`,
`credential_expires_at`, `duration_api_ms`, `duration_ms`,
`fast_mode_disabled_reason`, `fast_mode_state`, `first_content_frame_ms`,
`is_error`, `modelUsage`, `num_turns`, `permission_denials`, `queued_turn_count`,
`result`, `result_index`, `safety_stops`, `session_id`, `stop_reason`,
`subagent_stats`, `subtype`, `terminal_reason`, `time_to_request_ms`,
`total_cost_usd`, `ttft_ms`, `ttft_stream_ms`, `type`, `usage`, `uuid`. The final
text is in `result`. Check `is_error` and `permission_denials` as well.

## send-keys delay

None needed. Use `tmux send-keys -t <pane> -l "<text>"` then
`tmux send-keys -t <pane> Enter` back to back. Keep relay prompts short (see above).

## M1 checks (2026-12-07, Claude Code 2.1.339)

One hand-started session in a throwaway worktree, launched as
`OBS_AGENT=m1 OBS_HOME=<scratch> OBS_PROBE_DEBUG=1 claude --strict-mcp-config`
in tmux, with all hooks registered. The session started in auto mode; Shift+Tab
switched it to manual mode so permission prompts appeared.

| # | Question | Answer |
|---|---|---|
| 1 | Does a `Notification` fire after "No" to a permission prompt? What state is the agent in when `idle_prompt` arrives? | **No hook of any kind fires after "No"**, watched for 4.5 minutes, so no `idle_prompt` arrives and the agent stays `waiting`. After an Esc interrupt, also nothing in 95 s, so it stays `busy`. `idle_prompt` does fire exactly 60 s after a normal `Stop`, when the agent is already `idle`. `permission_prompt` fired 7 s after the prompt appeared, both times. |
| 2 | Is `total_input_tokens` the current context size? | **Yes.** At every status line update it equalled `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` from `current_usage`, and grew from 39,138 to 40,406 over six turns, several with tool calls. A running total would have passed 200k. |
| 3 | Does a failed `Bash` reach `PostToolUse`? | **No, only `PostToolUseFailure`.** Its payload has `tool_name`, `tool_input`, `error` (`"Exit code 1\nmkdir: ...: Read-only file system"`), `is_interrupt` and `duration_ms`, and no `tool_response`. A successful `Read` arrives as `PostToolUse` with `tool_input.file_path` (and `limit`/`offset` when given). The settings register `hook post-tool` for both events. |

Also seen:

- With `--strict-mcp-config`, the status line and all six hooks worked. (Part of
  the M3 "To confirm" item; that no MCP servers load is not checked yet.)
- A tagged prompt `[obs-relay 3f9a] ...` reached `UserPromptSubmit` verbatim.
- `/clear` gave `SessionStart` `source: clear` with a new `session_id`. No status
  line payload from the old session arrived after it.
- Probe timing with the state file lock: 28 ms warm (`obs doctor`).

Hook order around an approved permission prompt:

```text
22:13:03.683 UserPromptSubmit
22:13:11.045 Notification       permission_prompt  "Claude needs your permission"
22:13:17.745 PostToolUseFailure Bash (approved, then failed)
22:13:18.408 Stop
```

Captured payloads are in `tests/payloads/m1_*.json`.

## M3 checks (2026-12-07, Claude Code 2.1.304)

Two agents started by `obs launch` on the demo repo, each in its own worktree
(`~/projects/obs-demo-obs-<name>`), with `--strict-mcp-config`.

| # | Question | Answer |
|---|---|---|
| 1 | Does `claude --strict-mcp-config` start with no MCP servers, with the status line and all six hooks still working? | **The user's servers do not load; built-in ones do.** `/mcp` in an agent listed only "Built-in MCPs (always available)": `claude-in-chrome` (on, 22 tools) and `computer-use` (off). The user's stdio `memory` server and all claude.ai connectors were absent, and no MCP child process ran under either agent's `claude`. The status line (`store · ctx 40k 4%`) and the hooks (`state` busy/idle, `session_id`, tokens) worked, as in M1. |

Also seen:

- **Workspace trust dialog.** A session started in a folder Claude Code has not
  seen stops at "Is this a project you created or one you trust?" before the first
  prompt runs, with "No, exit" selected. Accepting it in a linked worktree records
  `projects["<main repo root>"].hasTrustDialogAccepted = true` in `~/.claude.json`
  (`$CLAUDE_CONFIG_DIR/.claude.json` if set): trust is keyed by the **main repo
  root**, not the worktree path, so one entry covers every agent. `obs launch` now
  sets that field before starting the agents (undocumented field). Checked: with
  the entry set to `false`, `obs launch` set it back and both agents started with
  no dialog.
- `/mcp` typed into an agent did not fire `UserPromptSubmit` (`last_prompt_at`
  unchanged). Slash commands that open a dialog are not prompts.
- A fresh agent session started at about 40k tokens, as in M0.
- The agents ran Claude Code **2.1.304** (Homebrew, "Update available"), while
  `claude` in a non-tmux shell here is 2.1.339: the tmux login shell finds a
  different `claude` on its PATH. M1 was checked on 2.1.339.
- `.claude/settings.local.json` may already be ignored by the user's global
  gitignore (here `**/.claude/settings.local.json`); `obs launch` then skips its
  exclude line.

## M4 checks (2026-12-07, Claude Code 2.1.304 in the panes)

Live runs on the demo repo with `--soft 50k --hard 60k --min-growth 15k`.

- **Run 1, "add tags and search to notes", agents told to work straight through.**
  No relay: each agent did its whole task in one turn and went idle once, at the
  end, with "Last step: yes" (rule 2), or under the 15k minimum growth (rule 3).
  This led to the continue prompts in SPEC section 8. A forced relay
  (`obs relay api`) then went through handoff, `/clear` and resume in 16 s,
  55,298 → 41,042 tokens.
- **Run 2, same goal, with continue prompts.** Each agent got one continue after
  step 1 and none after STATUS.md said done. Still no relay: whole-task growth was
  13k and 17k, and the task had only two steps.
- **Run 3, "add tags and search, per-note revision history with an undo endpoint,
  and Markdown export of all notes".** `notes-core` relayed on its own (reason
  `hard`) at 60,773 tokens: `relay_start` 01:19:46, `handoff_ok` 01:20:14 (handoff
  turn 28 s, STATUS.md 1,516 bytes), `cleared` 0.3 s later, `resumed` 1.7 s after
  that, `relay_done` 01:20:18 at 42,055 tokens. The fresh session went straight to
  step 3 from STATUS.md and committed it 30 s after the resume.

Also seen:

- `/clear` typed with `send-keys` gave `SessionStart` `source: clear` within 0.3 s.
  The first status line with known tokens arrived about 2 s after the resume
  prompt.
- The grey prompt suggestion Claude Code shows in an idle input box (for example
  "go ahead with step 2") does not get in the way: `send-keys -l` replaces it.
- Agents recorded "Done-when check: passing" and "Current step: done" as asked.
- STATUS.md is not committed (`.work/` is excluded); agents said so themselves.

## M9 checks (2026-12-10, Claude Code 2.1.304)

Checked with a Haiku 5.5 session in a scratch repo that read generated text files
one by one (`claude --model haiku --autocompact N`), reading the transcript's
`compact_boundary` records and a status line that dumped its JSON.

| # | Question | Answer |
|---|---|---|
| 1 | Does `--autocompact` change when Claude Code compacts? | **Yes.** `claude --help` lists `--autocompact <auto\|tokens>`, 100k-1M. With `100k` (18k-token reads) it compacted on its own (`trigger: auto`) at 77,865 tokens, down to 19,925. With `200k` (13.5k-token reads) calls at 161,078 and 163,805 went through, and it compacted at 167,941 and 170,651, down to about 23k. So with 200k it compacts at about 165k-170k. |
| 2 | Is `used_percentage` a percentage of the auto-compact window? | **No, not in 2.1.304.** With `--autocompact 100k`, 61,340 tokens showed as 6% and `context_window_size` was 1,000,000: the percentage is of `context_window_size`. The big runs showed the same (244k as 24%). This differs from answer 3 above and from SPEC.md section 2. Observatory's relay decisions use `total_input_tokens` only; the percentage is shown in `obs watch` and logged in `relay_start`. |
| 3 | What does the status line show right after an automatic compaction? | `total_input_tokens` 0 and `used_percentage` 0 until the next response, as after `/clear`. |
| 4 | Do prompts Claude Code makes itself fire `UserPromptSubmit`? | **Yes.** Seen in big run C-2: a `Bash` call passed its 120 s timeout and was moved to the background. When it ended, Claude Code queued a `<task-notification>...` prompt (a `queued_command` attachment in the transcript, not a user message), and `UserPromptSubmit` fired with it as `prompt`. obs-probe took it for a typed prompt, so `obs watch` paused the agent's continue prompts (`continue_paused`, reason `user prompt`) and the agent sat idle after its step. obs-probe now leaves prompts that start with `<task-notification>` out of `last_prompt_at`. |

