"""``getai agents register``: register, then (unless --no-key) generate, add and save a key."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..._client import AsyncGetaiClient
from ..._models import Agent, Key
from ..output.prompts import Confirm


@dataclass(frozen=True)
class RegisterResult:
    agent: Agent
    key: Key | None
    key_path: Path | None


async def register_with_key(
    client: AsyncGetaiClient,
    *,
    name: str,
    description: str | None,
    key_out: Path | None,
    no_key: bool,
    confirm: Confirm,
) -> RegisterResult:
    """If the VOC is not satisfied, hands off to the verification workflow."""
    raise NotImplementedError
