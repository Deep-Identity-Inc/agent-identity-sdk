"""Public ASID lookup models (both ASID kinds)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RecordKey:
    kid: str
    alg: str
    public_jwk: dict[str, Any]
    status: str
    expires_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True)
class AgentRecord:
    asid: str
    kind: str  # key | oauth_client
    status: str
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
        raise NotImplementedError
