# Status of agent "text"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- Step 1: jsonfmt.py (dumps, tostring, errdesc, loads_jq)
- Step 2: strings.py (all BUILTINS, indices/index/rindex 1.8 codepoint offsets)
- Step 3: formats.py (all 12 FORMATS)
- Step 4: mathfns.py (all math fns except Bessel j0/j1/y0/y1)
- Step 5: tests/test_text.py (20 tests, passing)

## Half-done
- nothing yet

## Decisions
- errdesc truncates the dump to 29 bytes (26 + '...'), as jq 1.8's 30-byte errbuf does
- Plan: 1 jsonfmt, 2 strings, 3 formats, 4 mathfns, 5 tests

## Open questions
- none
