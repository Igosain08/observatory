# Status of agent "text"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- jsonfmt.py (dumps, tostring, errdesc, loads_jq), strings.py, formats.py, mathfns.py, tests/test_text.py
- `python3 -m unittest discover -s tests -p 'test_text*.py'` passes

## Half-done
- j0/j1 via numeric integration; y0/y1 not implemented

## Decisions
- Number dump follows jvp_dtoa_fmt: exponent form when decpt <= -4 or decpt > ndigits+15, so 1e17 -> 1e+17, 1e-5 -> 1e-05 (2-digit exponent)
- errdesc truncates dump to 29 bytes (26 + "..."), jq 1.8 errbuf size 30
- tsv/csv row element error always says "csv row" (jq quirk)
- indices("") on strings gives []; empty array needle gives null

## Open questions
- none
