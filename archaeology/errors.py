"""Common actionable error text for user-facing failures."""

import shlex


def shell_arg(value: str) -> str:
    """Quote a dynamic argument for a copyable POSIX-shell invocation."""
    return shlex.quote(str(value))


def retry_message(message: str, invocation: str) -> str:
    """Append a concrete command a user can rerun after fixing the cause."""
    return f"{message}; retry with `{invocation}`"
