"""Agent models"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from ._dates import parse_json_iso_date, parse_required_iso_date

AgentStatus = Literal["active", "suspended", "revoked"]


@dataclass(frozen=True, slots=True, kw_only=True)
class SelfAsserted:
    vendor: str | None = None
    model: str | None = None
    version: str | None = None
    homepage: str | None = None
    contact: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> SelfAsserted:
        """Unset fields arrive as null (or the whole object as null); unknown fields are ignored."""
        data = data or {}

        return cls(
            vendor=_optional_str(data, "vendor"),
            model=_optional_str(data, "model"),
            version=_optional_str(data, "version"),
            homepage=_optional_str(data, "homepage"),
            contact=_optional_str(data, "contact"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Agent:
    asid: str
    name: str
    description: str | None = None
    status: AgentStatus
    require_dpop: bool
    self_asserted: SelfAsserted  # always present; unset fields are None
    active_key_count: int
    created_at: datetime
    updated_at: datetime
    suspended_at: datetime | None
    revoked_at: datetime | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Agent:
        require_dpop = data["require_dpop"]
        active_key_count = data["active_key_count"]

        if not isinstance(require_dpop, bool):
            raise TypeError("require_dpop")

        if not isinstance(active_key_count, int) or isinstance(active_key_count, bool):
            raise TypeError("active_key_count")

        return cls(
            asid=_required_str(data, "asid"),
            name=_required_str(data, "name"),
            description=_optional_str(data, "description"),
            status=_required_str(data, "status"),  # type: ignore[arg-type]
            require_dpop=require_dpop,
            self_asserted=SelfAsserted.from_dict(data.get("self_asserted")),
            active_key_count=active_key_count,
            created_at=parse_required_iso_date(data["created_at"]),
            updated_at=parse_required_iso_date(data["updated_at"]),
            suspended_at=parse_json_iso_date(data.get("suspended_at")),
            revoked_at=parse_json_iso_date(data.get("revoked_at")),
        )


@dataclass(frozen=True)
class AgentPage:
    items: list[Agent]
    next_cursor: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentPage:
        items = data["items"]

        if not isinstance(items, list):
            raise TypeError("items")

        return cls(
            items=[Agent.from_dict(item) for item in items],
            next_cursor=_optional_str(data, "next_cursor"),
        )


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
