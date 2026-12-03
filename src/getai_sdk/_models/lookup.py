"""Public ASID lookup models (both ASID kinds)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ._dates import parse_json_iso_date, parse_required_iso_date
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
