# Status of agent "solo"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- Part 1: lexer, parser, interp, values, paths, builtins registry, jqdefs, __init__; tests/test_core.py
- Part 2: jsonfmt, strings, formats, mathfns; tests/test_text.py
- Part 3: regex.py (Oniguruma Perl_NT -> re, match/capture/scan/splits/sub/gsub), dates.py; tests/test_regex.py, tests/test_dates.py
- Verified: unittest discover (71 tests) passes; examples/run.py 49/49.

## Half-done
- nothing

## Decisions
- Native arg cartesian order: last arg outermost; jq-defined `$` params and range: first outermost.
- Object construction: first pair outermost. String interpolation: first part varies fastest.
- limit/skip negative count -> error; "abc" * 0 -> "" and negative -> null (1.8).
- Regex default: ^/$ are string anchors (Perl_NT SINGLELINE); flag p = dot matches newline; n skips empty matches.
- regex.py: match/capture/scan/splits are GENERATORS (they can emit several outputs), test/split/2 are BUILTINS.
- sub/gsub with several replacement outputs: later matches vary slowest.
- builtins.py keeps tostring/tojson/@text/@json stand-ins, used only if strings/formats are missing.

## Open questions
- none
