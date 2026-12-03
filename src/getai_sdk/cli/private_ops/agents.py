"""CLI-only agent operations."""

from __future__ import annotations

from typing import Any

from ..._errors import InvalidInputError
from ..._models import Agent
from ...internal._operation import Operation, build_path, validate_name


def update_agent(
    asid: str,
    *,
    name: str | None = None,
    require_dpop: bool | None = None,
) -> Operation[Agent]:
    """PATCH /getai-agents/:asid."""
    body: dict[str, Any] = {}

    if name is not None:
        body["name"] = validate_name(name)

    if require_dpop is not None:
        body["require_dpop"] = require_dpop

    if not body:
        raise InvalidInputError(
            "Nothing to update: pass --name or --require-dpop/--no-require-dpop"
        )

    return Operation(method="PATCH", path=build_path("getai-agents", asid), model=Agent, json=body)
