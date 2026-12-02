"""CLI-only agent operations."""

from __future__ import annotations

from ..._models import Agent
from ...internal._operation import Operation


def update_agent(
    asid: str,
    *,
    name: str | None = None,
    require_dpop: bool | None = None,
) -> Operation[Agent]:
    """PATCH /getai-agents/:asid."""
    raise NotImplementedError
