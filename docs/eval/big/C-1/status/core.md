# Status of agent "core"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- values.py, lexer.py, parser.py: value model, tokenizer, parser (true/false/null are literals)
- interp.py: closure compiler, path tracking, assignment, `?//`, label/break, specials
  (empty error path getpath select recurse while until repeat limit first last range), Halt
- paths.py: getpath/setpath/delpaths
- builtins.py + jqdefs.py: natives, sort/group/min/max_by, any/all/isempty, fromstream, tostream,
  SQL builtins; merges strings/mathfns/regex/dates if present
- tests/test_core_parser.py, test_core_interp.py, test_core_builtins.py, test_core_scope.py: 20 pass
- examples/run.py: 37/49; the 12 failures are text/regex-dates names (not defined / format not available)

## Half-done
- nothing; working tree committed (ef317fd)

## Decisions
- Error text uses desc form: `Cannot index number with string ("a")` (README)
- Object construction: first pair varies fastest; binop/cmp: rhs is the outer loop
- repeat(f) = f | (., repeat) (matches the example case); string * 0 gives ""; reduce with empty update gives null
- Core defines tostring/tojson only as fallbacks (setdefault, native modules win)
- Native modules win over jqdefs of the same key

## Open questions
- none

## Next
- nothing; all steps done. examples/run.py 37/49, the 12 failures are text/regex-dates names only.
