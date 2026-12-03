"""Key models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ._dates import parse_json_iso_date, parse_required_iso_date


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
        public_jwk = data["public_jwk"]

        if not isinstance(public_jwk, dict):
            raise TypeError("public_jwk")

        return cls(
            kid=_required_str(data, "kid"),
            alg=_required_str(data, "alg"),
            status=_required_str(data, "status"),
            public_jwk=public_jwk,
            label=_optional_str(data, "label"),
            expires_at=parse_required_iso_date(data["expires_at"]),
            revoked_at=parse_json_iso_date(data.get("revoked_at")),
        )


@dataclass(frozen=True)
class KeyList:
    items: list[Key]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> KeyList:
        items = data["items"]

        if not isinstance(items, list):
            raise TypeError("items")

        return cls(items=[Key.from_dict(item) for item in items])


def _required_str(data: dict[str, Any], key: str) -> str:
    value = data[key]

    if not isinstance(value, str):
        raise TypeError(key)

    return value


def _optional_str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)

    if value is not None and not isinstance(value, str):
        raise TypeError(key)

    return value
