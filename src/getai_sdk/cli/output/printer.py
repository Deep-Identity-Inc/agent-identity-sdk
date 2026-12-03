"""Rendering of models and results for the terminal: readable text, or JSON with ``--json``."""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from ..._models import Agent, Key


def print_result(value: Any, *, json_output: bool = False) -> None:
    """Print a model, or a list of them, as text or as JSON."""
    if json_output:
        print(json.dumps(to_jsonable(value), indent=2))

        return

    if isinstance(value, list):
        print(_format_list(value))
    else:
        print(_format_one(value))


def print_error(message: str) -> None:
    print(message, file=sys.stderr)


def to_jsonable(value: Any) -> Any:
    """Dataclasses become objects, datetimes ISO 8601 strings, and sequences lists."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, dict):
        return {key: to_jsonable(member) for key, member in value.items()}

    if isinstance(value, (list, tuple)):
        return [to_jsonable(member) for member in value]

    return value


def format_time(value: datetime | None) -> str:
    if value is None:
        return "-"

    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _format_one(value: Any) -> str:
    if isinstance(value, Agent):
        return _format_agent(value)

    if isinstance(value, Key):
        return _format_key(value)

    return _format_fields(to_jsonable(value))


def _format_list(values: Sequence[Any]) -> str:
    if not values:
        return "Nothing found."

    if all(isinstance(value, Agent) for value in values):
        return _format_agent_table(values)

    if all(isinstance(value, Key) for value in values):
        return _format_key_table(values)

    return "\n\n".join(_format_one(value) for value in values)


def _format_agent(agent: Agent) -> str:
    fields: list[tuple[str, str]] = [
        ("asid", agent.asid),
        ("name", agent.name),
        ("description", agent.description or "-"),
        ("status", agent.status),
        ("require_dpop", "yes" if agent.require_dpop else "no"),
        ("active keys", str(agent.active_key_count)),
        ("created", format_time(agent.created_at)),
        ("updated", format_time(agent.updated_at)),
    ]

    if agent.suspended_at is not None:
        fields.append(("suspended", format_time(agent.suspended_at)))

    if agent.revoked_at is not None:
        fields.append(("revoked", format_time(agent.revoked_at)))

    for name, member in dataclasses.asdict(agent.self_asserted).items():
        if member is not None:
            fields.append((name, member))

    return _align(fields)


def _format_key(key: Key) -> str:
    fields: list[tuple[str, str]] = [
        ("kid", key.kid),
        ("alg", key.alg),
        ("status", key.status),
        ("label", key.label or "-"),
        ("expires", format_time(key.expires_at)),
    ]

    if key.revoked_at is not None:
        fields.append(("revoked", format_time(key.revoked_at)))

    return _align(fields)


def _format_key_table(keys: Sequence[Key]) -> str:
    return _table(
        ("KID", "ALG", "STATUS", "LABEL", "EXPIRES"),
        [
            (key.kid, key.alg, key.status, key.label or "-", format_time(key.expires_at))
            for key in keys
        ],
    )


def _format_agent_table(agents: Sequence[Agent]) -> str:
    return _table(
        ("ASID", "NAME", "STATUS", "KEYS", "CREATED"),
        [
            (
                agent.asid,
                agent.name,
                agent.status,
                str(agent.active_key_count),
                format_time(agent.created_at),
            )
            for agent in agents
        ],
    )


def _table(header: tuple[str, ...], body: Sequence[tuple[str, ...]]) -> str:
    rows = [header, *body]
    widths = [max(len(row[column]) for row in rows) for column in range(len(header))]

    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    )


def _format_fields(data: Any) -> str:
    if not isinstance(data, dict):
        return str(data)

    return _align(
        [(str(key), "-" if member is None else str(member)) for key, member in data.items()]
    )


def _align(fields: Sequence[tuple[str, str]]) -> str:
    width = max(len(name) for name, _ in fields) + 1

    return "\n".join(f"{(name + ':').ljust(width)} {member}" for name, member in fields)
