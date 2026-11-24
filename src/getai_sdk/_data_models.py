from dataclasses import dataclass
from datetime import datetime
from typing import Literal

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
    status: AgentStatus
    require_dpop: bool
    self_asserted: SelfAsserted
    active_key_count: int
    created_at: datetime
    updated_at: datetime
    suspended_at: datetime | None
    revoked_at: datetime | None


# @dataclass(frozen=True, slots=True, kw_only=True)
# class Page(Generic[T]):
#     items: tuple[T, ...]
#     next_cursor: str | None  # None on the last page
