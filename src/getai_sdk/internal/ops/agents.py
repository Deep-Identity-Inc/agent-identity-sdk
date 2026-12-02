"""Operations on AI agents: register, get, list, suspend, resume, revoke."""

from __future__ import annotations

from ..._models import Agent, AgentPage
from .._operation import Operation


def register_agent(
    name: str,
    *,
    description: str | None = None,
    self_asserted: dict[str, str] | None = None,
) -> Operation[Agent]:
    """POST /getai-agents. Needs an idempotency key."""
    raise NotImplementedError


def get_agent(asid: str) -> Operation[Agent]:
    """GET /getai-agents/:asid."""
    raise NotImplementedError


def list_agents_page(
    *, cursor: str | None = None, limit: int | None = None
) -> Operation[AgentPage]:
    """GET /getai-agents. One page; the flavor-specific loop follows ``next_cursor``."""
    raise NotImplementedError


def suspend_agent(asid: str, *, reason: str | None = None) -> Operation[Agent]:
    """POST /getai-agents/:asid/suspend."""
    raise NotImplementedError


def resume_agent(asid: str) -> Operation[Agent]:
    """POST /getai-agents/:asid/resume."""
    raise NotImplementedError


def revoke_agent(asid: str, *, reason: str | None = None) -> Operation[Agent]:
    """POST /getai-agents/:asid/revoke."""
    raise NotImplementedError
