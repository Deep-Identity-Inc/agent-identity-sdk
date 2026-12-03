"""
``Operation[T]``: a pure description of one API call (no I/O).

The sync and async resources, and the CLI, all build operations through the
builders in ``internal/ops`` and run them through their own http client. This is
the only place API paths and payload shapes are defined.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic
from urllib.parse import quote

from .._errors import GetaiError, InvalidInputError
from ._http import HttpMethodType, T


@dataclass(frozen=True, kw_only=True)
class Operation(Generic[T]):
    method: HttpMethodType
    path: str
    model: type[T]
    json: Any = None
    params: dict[str, Any] | None = None
    headers: dict[str, str] | None = None  # extra headers, merged over the client's defaults
    idempotency_key: bool = False


def build_path(*segments: str) -> str:
    """
    Join path segments into a request path, URL-quoting each one so an identifier
    can never change the route (``build_path("getai-agents", asid, "keys")``).

    Empty segments and ``.`` / ``..`` are refused: they would silently hit a
    different route (``/getai-agents/`` is the list route, ``..`` climbs out of one).
    """
    parts: list[str] = []

    for segment in segments:
        if not segment or segment in (".", ".."):
            raise GetaiError(f"Invalid path segment: {segment!r}")

        parts.append(quote(segment, safe=""))

    return "/" + "/".join(parts)


# Input validation shared by every caller (registry rules from the requirements).


NAME_MAX_LENGTH = 80
DESCRIPTION_MAX_LENGTH = 500
SELF_ASSERTED_FIELDS = frozenset({"vendor", "model", "version", "homepage", "contact"})
SELF_ASSERTED_MAX_LENGTH = 200


def validate_name(name: str) -> str:
    """1 to 80 characters after trimming. Returns the trimmed name."""
    if not isinstance(name, str):
        raise InvalidInputError("name must be a string", field="name")

    trimmed = name.strip()

    if not 1 <= len(trimmed) <= NAME_MAX_LENGTH:
        raise InvalidInputError(
            f"name must be 1 to {NAME_MAX_LENGTH} characters after trimming", field="name"
        )

    return trimmed


def validate_description(description: str | None) -> str | None:
    """Up to 500 characters."""
    if description is None:
        return None

    if not isinstance(description, str):
        raise InvalidInputError("description must be a string", field="description")

    if len(description) > DESCRIPTION_MAX_LENGTH:
        raise InvalidInputError(
            f"description must be at most {DESCRIPTION_MAX_LENGTH} characters", field="description"
        )

    return description


def validate_self_asserted(self_asserted: dict[str, str] | None) -> dict[str, str] | None:
    """Only vendor, model, version, homepage and contact; each up to 200 characters."""
    if self_asserted is None:
        return None

    if not isinstance(self_asserted, dict):
        raise InvalidInputError("self_asserted must be an object", field="self_asserted")

    for key, value in self_asserted.items():
        if key not in SELF_ASSERTED_FIELDS:
            raise InvalidInputError(
                f"self_asserted.{key} is not allowed; use only "
                f"{', '.join(sorted(SELF_ASSERTED_FIELDS))}",
                field="self_asserted",
            )

        if not isinstance(value, str) or len(value) > SELF_ASSERTED_MAX_LENGTH:
            raise InvalidInputError(
                f"self_asserted.{key} must be a string of at most {SELF_ASSERTED_MAX_LENGTH} "
                "characters",
                field=f"self_asserted.{key}",
            )

    return dict(self_asserted)
