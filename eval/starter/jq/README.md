# jqlite

Build jq in pure Python (3.11+, standard library only): the jq 1.8 language and
its builtin functions, behaving like the real `jq`.

## Interface

```python
import jqlite

program = jqlite.compile(".a | map(. + 1)")   # raises jqlite.JqError if it does not compile
for out in program.run({"a": [1, 2]}):          # an iterator over the outputs
    print(out)                                  # [2, 3]
```

- `compile(text)` parses and compiles a program. Syntax errors, and references to
  undefined functions or variables, raise `JqError` here, as they do in jq.
- `program.run(value)` takes one input and returns an iterator over the outputs,
  produced lazily, so `limit(3; repeat(1))` ends. An error the program does not
  catch raises `JqError` from the iterator, after any outputs before it.
- Inputs and outputs are plain Python values, as `json.loads` returns them.

## Scope

All of jq 1.8 that a single input can exercise:

- The language: paths and slices, `..`, `?`, `//`, comparisons, arithmetic on
  every type, string interpolation, `if`/`elif`, `try`/`catch`, `error`,
  `reduce`, `foreach`, `label`/`break`, `def` with filter and `$` parameters,
  recursion and closures, `as` bindings with destructuring and `?//`, `$__loc__`,
  update-assignment (`=`, `|=`, `+=` ...) and optional object keys.
- The builtins: everything in the jq 1.8 manual except modules (`import`,
  `include`), more inputs (`input`, `inputs`), the environment (`env`, `$ENV`) and
  file names. That includes paths (`path`, `paths`, `getpath`, `setpath`,
  `delpaths`, `del`, `pick`, `to_entries` ...), generators (`range`, `limit`,
  `first`, `until`, `repeat`, `recurse` ...), strings (`split`, `ltrimstr`,
  `trim`, `ascii_downcase`, `implode`, `tojson`, `fromjson` ...), regular
  expressions (`test`, `match`, `capture`, `scan`, `splits`, `sub`, `gsub`), math
  functions, dates (`strftime`, `strptime`, `mktime`, `gmtime`, `todate` ...), SQL
  builtins, and the formats `@text @json @html @uri @csv @tsv @sh @base64
  @base64d @base32 @base32d`.
- jq's exact output: error messages (`try (1 | .a) catch .` gives
  `"Cannot index number with string (\"a\")"`), number and string formatting in
  `tostring` and `tojson`, and jq's sort order of values.
- Numbers: either jq's model works, plain doubles or decNumber literals, as long
  as `have_decnum` says which. Inputs arrive from `json.loads`, so doubles are the
  simpler choice.
- Regular expressions follow Oniguruma as jq uses it; Python's `re` is close
  enough for most of it.

## Checking your work

`python3 examples/run.py` runs the examples in `examples/cases.json`. They are only
a sample: a separate, much larger test suite decides how complete jqlite is.
