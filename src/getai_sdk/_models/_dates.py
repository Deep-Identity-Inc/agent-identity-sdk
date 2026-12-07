"""Timestamp parsing shared by the response models."""

from __future__ import annotations

import re
from datetime import datetime, timezone

# Python 3.10's fromisoformat only takes 3 or 6 fractional digits; JS and others send 1 to 9.
_FRACTION = re.compile(r"\.(\d+)")


def _even_fraction(text: str) -> str:
    return _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), text, count=1)


def parse_json_iso_date(date: str | None) -> datetime | None:
    """
    Parse an ISO 8601 UTC timestamp from the server, or None for a missing one.

    Both spellings occur: ``2026-11-25T13:35:00+00:00`` and the form JS stores,
    ``2026-11-23T18:05:25.038Z``. ``datetime.fromisoformat`` rejects the trailing
    ``Z`` before Python 3.11, so it is swapped for ``+00:00`` first. The result is
    always timezone-aware; a timestamp with no offset is taken as UTC.

    Raises ``ValueError`` for anything else, which the http layer reports as a
    response that didn't match the model.
    """
    if date is None:
        return None

    if not isinstance(date, str):
        raise ValueError(f"Expected an ISO 8601 string, got {type(date).__name__}")

    text = date[:-1] + "+00:00" if date.endswith(("Z", "z")) else date

    try:
        parsed = datetime.fromisoformat(_even_fraction(text))
    except ValueError as err:
        raise ValueError(f"Invalid ISO 8601 timestamp: {date!r}") from err

    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def parse_required_iso_date(date: str | None) -> datetime:
    """Like ``parse_json_iso_date`` for a field the server always sends."""
    parsed = parse_json_iso_date(date)

    if parsed is None:
        raise ValueError("Expected an ISO 8601 timestamp, got null")

    return parsed
