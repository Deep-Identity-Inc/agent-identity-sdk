"""Agent models"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

AgentStatus = Literal["active", "suspended", "revoked"]


@dataclass(frozen=True, slots=True, kw_only=True)
class SelfAsserted:
    vendor: str | None = None
    model: str | None = None
    version: str | None = None
    homepage: str | None = None
    contact: str | None = None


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
        raise NotImplementedError


@dataclass(frozen=True)
class AgentPage:
    items: list[Agent]
    next_cursor: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentPage:
        raise NotImplementedError
