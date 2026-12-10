# Status of agent "core"

Current step: 1 done
Next step: 2 = interp.py + paths.py + __init__.py (evaluator, API); 3 = builtins.py + jqdefs.py; 4 = tests/test_core*.py and run.py fixes
Last step: no
Done-when check: not passing yet

## Plan
1. values.py (value model, errors, sort order, arithmetic), lexer.py, parser.py (AST tuples)
2. interp.py (generator evaluator with path tracking), paths.py (getpath/setpath/delpaths), __init__.py
3. builtins.py (native + special builtins, native-module merge), jqdefs.py (jq-defined builtins)
4. tests/test_core*.py, run examples/run.py, fix

## Done
- step 1: values.py, lexer.py, parser.py (tuple AST; 'paren' node wraps parenthesised exprs; all example programs parse)

## Half-done
- nothing yet

## Decisions
- Error text for string-key indexing follows README: `Cannot index number with string ("a")`.
- String * n: n<0 or nan -> null, otherwise repeat int(n) times (jq 1.8 behaviour as remembered).
- Natives win over core on name clashes; core only adds tostring/tojson stand-ins.

## Open questions
- none
