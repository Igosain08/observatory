# Status of agent "core"

Current step: done
Next step: none (merge check: run examples/run.py + full unittest after all branches merge)
Last step: yes
Done-when check: passing

## Done
- step 4: tests/test_core_eval.py (65 tests); core suite 78 passing
- step 1: values.py, lexer.py, parser.py, tests/test_core_parser.py (13 passing)
- step 2: paths.py, interp.py (evaluator + compile-time resolver), __init__.py (JqError, compile, Program.run)
- step 3: builtins.py (specials, native-module merge, FORMATS, format/1, stand-ins), jqdefs.py
- examples/run.py: 37/49; the 12 failures are all text/regex-dates names ('not defined' / 'not a valid format')

## Half-done
- nothing

## Decisions
- AST = tuples; ev(node, env, path, value) yields (path, value); path None when not tracking, INVALID after non-path expr
- Registry priority: core specials/natives > native modules > jqdefs > stand-ins (tostring/tojson/fromjson/tostream)
- Cartesian order: binary ops rhs outer; objects/strings/natives first-arg fastest; $params first outer
- limit/skip negative count raise errors; nth(n;f)=first(skip(n;f)); last(empty)=empty; reduce with empty update gives null
- Step 4 tests to cover: compile errors for `{`, `foo(1)`, `. as [$a] | $b`; lazy limit(3;repeat(1)); paths/assignment; label/break; ?//; sort order; error messages; parse of each README syntax form

## Open questions
- none
