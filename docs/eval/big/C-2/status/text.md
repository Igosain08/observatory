# Status of agent "text"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- jsonfmt.py, strings.py, formats.py, mathfns.py, tests/test_text.py; all text tests pass

## Half-done
- nothing yet

## Decisions
- Number format follows jq dtoa rules: exponent form when decpt <= -4 or decpt > ndigits+15 (1e17 -> 1e+17).
- Bessel functions (j0, j1, y0, y1) not implemented (no stdlib support).
- indices with no match returns [] (not null).

## Open questions
- none
