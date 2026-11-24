"""Agent models. Fields follow the requirements; confirm against the open-api spec."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Agent:
    asid: str
    name: str
    status: str  # active | suspended | revoked
    description: str | None
    require_dpop: bool
    self_asserted: dict[str, str]
    created_at: datetime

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
