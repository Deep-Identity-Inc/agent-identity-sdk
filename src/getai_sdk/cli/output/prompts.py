"""Confirmations. Workflows receive these as callbacks and never prompt themselves."""

from __future__ import annotations

from collections.abc import Callable

Confirm = Callable[[str], bool]


def confirm(question: str) -> bool:
    raise NotImplementedError
