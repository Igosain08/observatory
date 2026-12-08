"""A JSON Schema (draft 2020-12) validator. Standard library only."""


def validate(instance, schema) -> bool:
    """Return True if `instance` is valid against `schema`, else False.

    `instance` and `schema` are plain Python values as `json.loads` returns them.
    """
    raise NotImplementedError
