"""The engine. It never prints and knows nothing about who calls it.

`job.transcribe` is the only entry point callers should use.
"""


class EngineError(Exception):
    """A problem the user can act on (bad input, nothing detected, ...)."""
