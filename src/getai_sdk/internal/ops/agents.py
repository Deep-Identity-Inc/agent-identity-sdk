"""Operations on AI agents: register, get, list, suspend, resume, revoke."""

from __future__ import annotations

from typing import Any

from ..._models import Agent, AgentPage, AgentStatus
from .._operation import (
    Operation,
    build_path,
    validate_description,
    validate_name,
    validate_self_asserted,
)

PATH = "getai-agents"


def register_agent(
    name: str,
    *,
    description: str | None = None,
    self_asserted: dict[str, str] | None = None,
) -> Operation[Agent]:
    """POST /getai-agents. Needs an idempotency key."""
    body: dict[str, Any] = {"name": validate_name(name)}

    description = validate_description(description)
    self_asserted = validate_self_asserted(self_asserted)

    if description is not None:
        body["description"] = description

    if self_asserted is not None:
        body["self_asserted"] = self_asserted

    return Operation(
        method="POST", path=build_path(PATH), model=Agent, json=body, idempotency_key=True
    )


def get_agent(asid: str) -> Operation[Agent]:
    """GET /getai-agents/:asid."""
    return Operation(method="GET", path=build_path(PATH, asid), model=Agent)


def list_agents_page(
    *,
    cursor: str | None = None,
    limit: int | None = None,
    status: AgentStatus | None = None,
) -> Operation[AgentPage]:
    """GET /getai-agents. One page; the flavor-specific loop follows ``next_cursor``."""
    params: dict[str, Any] = {}

    if cursor is not None:
        params["cursor"] = cursor

    if limit is not None:
        params["limit"] = limit

    if status is not None:
        params["status"] = status

    return Operation(method="GET", path=build_path(PATH), model=AgentPage, params=params or None)


def suspend_agent(asid: str, *, reason: str | None = None) -> Operation[Agent]:
    """POST /getai-agents/:asid/suspend."""
    return _transition(asid, "suspend", reason)


def resume_agent(asid: str) -> Operation[Agent]:
    """POST /getai-agents/:asid/resume."""
    return _transition(asid, "resume", None)


def revoke_agent(asid: str, *, reason: str | None = None) -> Operation[Agent]:
    """POST /getai-agents/:asid/revoke."""
    return _transition(asid, "revoke", reason)


def _transition(asid: str, action: str, reason: str | None) -> Operation[Agent]:
    return Operation(
        method="POST",
        path=build_path(PATH, asid, action),
        model=Agent,
        json={} if reason is None else {"reason": reason},
    )
