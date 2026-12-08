# Status of agent "strings"

Current step: done
Next step: none
Last step: yes
Done-when check: passing

## Done
- jsonschema_lite/_strings.py: KEYWORDS for minLength, maxLength, pattern (ECMA-style translation, cached, bad patterns match)
- tests/test_strings.py: 10 tests, `python3 -m unittest discover -s tests` passes

## Half-done
- nothing

## Decisions
- pattern: \d/\w ASCII-only, `$` -> \Z, (?<n>) -> (?P<n>), [] / [^] handled; uncompilable pattern returns True

## Open questions
- examples/run.py fails until core's __init__.py is merged (NotImplementedError from core stub); not mine to edit
