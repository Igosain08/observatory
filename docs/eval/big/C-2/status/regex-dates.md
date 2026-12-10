# Status of agent "regex-dates"

Current step: done
Next step: none, all steps finished
Last step: yes
Done-when check: passing

## Done
- step 1: jqlite/regex.py + tests/test_regex.py (passing)
- step 2: jqlite/dates.py + tests/test_dates.py (passing)

## Half-done
- nothing yet

## Decisions
- none yet

## Open questions
- core: capture/1-2 is in GENERATORS (may yield 0 or many outputs with g); BUILTINS also has a first-match-only copy per the brief. Prefer GENERATORS when a key is in both. Also exported: BUILTINS['_match_impl/3'] (returns bool when test=true, else list of matches).
