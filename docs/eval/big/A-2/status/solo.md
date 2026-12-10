# Status of agent "solo"

Current step: done
Next step: none, all steps finished
Last step: yes
Done-when check: passing

## Done
- Part 1: lexer, parser, interp, values, paths, builtins, jqdefs, __init__; tests/test_core.py passes; examples/run.py fails only text/regex/date cases

- Part 2: jsonfmt, strings, formats, mathfns + tests/test_text.py pass; examples 43/49 (rest are regex/date)

- Part 3: regex.py (GENERATORS for match/capture/scan/splits, BUILTINS test/split2, CLOSURE sub/gsub, cartesian product for multi-output repl), dates.py + tests pass; examples 49/49; all 4 test patterns pass

## Half-done
- nothing yet

## Decisions
- cartesian order: binop/natives rhs/last arg outermost; object construction first key outermost; string interpolation last part outermost
- error-value truncation: 30-byte buffer (values.ERR_TRUNC), text step may move this into jsonfmt.errdesc
- INDEX/IN test deferred until tostring exists (part 2)

## Open questions
- none
