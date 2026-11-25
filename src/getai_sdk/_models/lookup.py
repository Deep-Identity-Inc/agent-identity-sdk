"""Public ASID lookup models (both ASID kinds)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .agents import AgentStatus


@dataclass(frozen=True)
class RecordKey:
    kid: str
    alg: str
    public_jwk: dict[str, Any]
    status: str
    expires_at: datetime
    revoked_at: datetime | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecordKey:
        return cls(
            kid=data["kid"],
            alg=data["alg"],
            # The server sends the public key as `jwk`.
            public_jwk=data["jwk"],
            status=data["status"],
            expires_at=parse_required_iso_date(data["expires_at"]),
            revoked_at=parse_json_iso_date(data.get("revoked_at")),
        )


@dataclass(frozen=True, kw_only=True)
class AgentRecord:
    asid: str
    kind: str  # key | oauth_client
    status: AgentStatus
    status_changed_at: datetime | None
    verified: bool
    verified_at: datetime | None
    created_at: datetime
    # key kind only
    name: str | None = None
    keys: list[RecordKey] | None = None
    require_dpop: bool | None = None
    self_asserted: dict[str, str] | None = None
    # oauth_client kind only
    product: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentRecord:
        raw_keys = data.get("keys")

        return cls(
            asid=data["asid"],
            kind=data["kind"],
            status=data["status"],
            status_changed_at=parse_json_iso_date(data.get("status_changed_at")),
            verified=data["verified"],
            verified_at=parse_json_iso_date(data.get("verified_at")),
            created_at=parse_required_iso_date(data["created_at"]),
            name=data.get("name"),
            keys=None if raw_keys is None else [RecordKey.from_dict(k) for k in raw_keys],
            require_dpop=data.get("require_dpop"),
            self_asserted=data.get("self_asserted"),
            product=data.get("product"),
        )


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
        parsed = datetime.fromisoformat(text)
    except ValueError as err:
        raise ValueError(f"Invalid ISO 8601 timestamp: {date!r}") from err

    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def parse_required_iso_date(date: str | None) -> datetime:
    """Like ``parse_json_iso_date`` for a field the server always sends."""
    parsed = parse_json_iso_date(date)

    if parsed is None:
        raise ValueError("Expected an ISO 8601 timestamp, got null")

    return parsed
