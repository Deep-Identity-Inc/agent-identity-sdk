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
        public_jwk = data["jwk"]

        if not isinstance(public_jwk, dict):
            raise TypeError("jwk")

        return cls(
            kid=_str(data, "kid"),
            alg=_str(data, "alg"),
            # The server sends the public key as `jwk`.
            public_jwk=public_jwk,
            status=_str(data, "status"),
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
        verified = data["verified"]

        if raw_keys is not None and not isinstance(raw_keys, list):
            raise TypeError("keys")

        if not isinstance(verified, bool):
            raise TypeError("verified")

        return cls(
            asid=_str(data, "asid"),
            kind=_str(data, "kind"),
            status=_str(data, "status"),  # type: ignore[arg-type]
            status_changed_at=parse_json_iso_date(data.get("status_changed_at")),
            verified=verified,
            verified_at=parse_json_iso_date(data.get("verified_at")),
            created_at=parse_required_iso_date(data["created_at"]),
            name=_opt_str(data, "name"),
            keys=None if raw_keys is None else [RecordKey.from_dict(k) for k in raw_keys],
            require_dpop=_opt_bool(data, "require_dpop"),
            self_asserted=_opt_str_map(data, "self_asserted"),
            product=_opt_str(data, "product"),
        )


def _str(data: dict[str, Any], key: str) -> str:
    value = data[key]

    if not isinstance(value, str):
        raise TypeError(key)

    return value


def _opt_str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)

    if value is not None and not isinstance(value, str):
        raise TypeError(key)

    return value


def _opt_bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)

    if value is not None and not isinstance(value, bool):
        raise TypeError(key)

    return value


def _opt_str_map(data: dict[str, Any], key: str) -> dict[str, str] | None:
    value = data.get(key)

    if value is None:
        return None

    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise TypeError(key)

    return value
