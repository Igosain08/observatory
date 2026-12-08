# jsonschema_lite

Build a validator for JSON Schema draft 2020-12 in pure Python (3.11+, standard
library only).

## Interface

```python
from jsonschema_lite import validate

validate(instance, schema) -> bool
```

`instance` and `schema` are plain Python values, as `json.loads` returns them.
`validate` returns True if the instance is valid against the schema, else False.
It must not raise for any valid schema in scope.

## Scope

Implement these keywords with their draft 2020-12 meaning:

$keywords

A schema may also be `true` (everything is valid) or `false` (nothing is). Ignore
any keyword not listed above.

Mind JSON's rules, not Python's: `1` and `1.0` are the same number (and both are
integers for `"type": "integer"`), but `true` is not `1` and `false` is not `0`.
Strings count length in Unicode code points.

## Checking your work

`python3 examples/run.py` runs the examples in `examples/cases.json`. They are only
a sample: a separate, larger test suite decides how complete the validator is.
