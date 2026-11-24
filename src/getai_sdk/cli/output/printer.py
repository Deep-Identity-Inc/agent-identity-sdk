"""Rendering of models and results for the terminal."""

from __future__ import annotations

from typing import Any


def print_result(value: Any) -> None:
    raise NotImplementedError


def print_error(message: str) -> None:
    raise NotImplementedError
