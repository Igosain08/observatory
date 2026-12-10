# Status of agent "regex-dates"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- step 1: jqlite/regex.py + tests/test_regex.py
- step 2: jqlite/dates.py + tests/test_dates.py

## Half-done
- nothing yet

## Decisions
- match/capture (multi-output) live in GENERATORS only, not BUILTINS; BUILTINS has test/1-2, split/2, _match_impl/3
- error value truncation uses 11 bytes + '...' (private _errdesc)
- sub/gsub multi-output: cartesian, first match varies slowest

## Open questions
- core: match/capture are in GENERATORS (multi-output), not BUILTINS; split/2, test/1-2 are BUILTINS; also _match_impl/3 in BUILTINS.
- core: dateadd/2 and datesub/2 take (input, u, n) per the native interface.
