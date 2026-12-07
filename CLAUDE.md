# Observatory

A Python CLI that runs several Claude Code agents in parallel on one repo: it splits
a goal into tasks (splitter), keeps each agent's context fresh (relay), and checks
that the branches merge (merge check). The full design is in SPEC.md.

## How to work in this repo

- Build one milestone per session, in the order in SPEC.md section 12. Stop when
  the milestone's "Done when" is met. Do not start the next milestone.
- Read only the SPEC.md sections the milestone needs, not the whole file.
- If a platform fact in SPEC.md section 2 is wrong, stop and tell me before working
  around it.
- Ask before adding any dependency not listed in SPEC.md section 11.

## Layout

- `src/observatory/` – the package. One module per area, listed in SPEC.md section 3
- `src/observatory/probe.py` – `obs-probe`. Standard library only, must stay fast
- `tests/` – pytest. Git tests use a temporary repo fixture. No real API calls
- `demo/` – small app the agents work on during demos
- `docs/` – GitHub Pages site and `platform-notes.md`

## Commands

- Install for local use: `uv tool install --editable .`
- Test: `uv run pytest -q`
- Lint: `uv run ruff check .`

## Rules

- Use uv, never pip.
- Never import Typer, Rich or PyYAML from `probe.py` or `state.py`.
- Every `obs-probe` handler exits 0, even on error.
- Commit at the end of each milestone with a message that says what changed.

## Current state

@NOTES.md
