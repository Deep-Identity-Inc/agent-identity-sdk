"""Key models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Key:
    kid: str
    alg: str  # EdDSA | ES256
    status: str  # active | revoked | expired
    public_jwk: dict[str, Any]
    label: str | None
    expires_at: datetime
    revoked_at: datetime | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Key:
        raise NotImplementedError


@dataclass(frozen=True)
class KeyList:
    items: list[Key]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> KeyList:
        raise NotImplementedError
