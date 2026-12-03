"""Confirmations. Workflows receive these as callbacks and never prompt themselves."""

from __future__ import annotations

import sys
from collections.abc import Callable

from ..._errors import GetaiError

Confirm = Callable[[str], bool]


def confirm(question: str) -> bool:
    """Ask a yes/no question (default no). With no terminal there is nobody to ask: it fails."""
    if not sys.stdin.isatty():
        raise GetaiError("This needs confirmation but there is no terminal. Re-run with --yes.")

    try:
        answer = input(f"{question} [y/N] ")
    except EOFError:
        return False

    return answer.strip().lower() in ("y", "yes")
