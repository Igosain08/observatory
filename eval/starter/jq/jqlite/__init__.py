"""jq in pure Python. Standard library only."""


class JqError(Exception):
    """A compile error, or a runtime error that the jq program did not catch."""


class Program:
    def run(self, value):
        """Run the program on one input. Returns an iterator over its outputs."""
        raise NotImplementedError


def compile(program: str) -> Program:  # noqa: A001
    """Parse and compile a jq program. Raises JqError if it does not compile."""
    raise NotImplementedError
