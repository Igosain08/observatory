# Status of agent "regex-dates"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- jqlite/regex.py: test, match, capture, scan, splits, split/2, _match_impl/3, sub/gsub
- jqlite/dates.py: all date builtins
- tests/test_regex.py, tests/test_dates.py (both discover commands pass)

## Half-done
- nothing

## Decisions
- match/1-2 and capture/1-2 are in both BUILTINS (first output only) and GENERATORS (all outputs); core should prefer GENERATORS.
- sub/gsub with several replacement outputs: cartesian product, first match varies slowest.
- timegm/0 is an alias of mktime/0.

## Open questions
- none
