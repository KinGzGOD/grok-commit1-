"""Errors a caller can show without a traceback."""


class GrokCommitError(RuntimeError):
    """A user-facing failure: bad usage, git, or the Grok API."""
