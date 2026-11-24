"""
``Operation[T]``: a pure description of one API call (no I/O).

The sync and async resources, and the CLI, all build operations through the
builders in ``internal/ops`` and run them through their own http client. This is
the only place API paths and payload shapes are defined.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic

from ._http import HttpMethodType, T


@dataclass(frozen=True)
class Operation(Generic[T]):
    method: HttpMethodType
    path: str
    model: type[T] | None
    json: Any = None
    params: dict[str, Any] | None = None
    idempotency_key: bool = False


# Input validation shared by every caller (registry rules from the requirements).


def validate_name(name: str) -> str:
    """1 to 80 characters after trimming. Returns the trimmed name."""
    raise NotImplementedError


def validate_description(description: str | None) -> str | None:
    """Up to 500 characters."""
    raise NotImplementedError


def validate_self_asserted(self_asserted: dict[str, str] | None) -> dict[str, str] | None:
    """Only vendor, model, version, homepage and contact; each up to 200 characters."""
    raise NotImplementedError
