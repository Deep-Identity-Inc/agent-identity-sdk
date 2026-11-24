"""``getai keys rotate``: new key, add, prove it works, then revoke the old one."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..._client import AsyncGetaiClient
from ..._models import Key


@dataclass(frozen=True)
class RotateResult:
    new_key: Key
    revoked_key: Key
    key_path: Path


async def rotate_key(client: AsyncGetaiClient, asid: str, *, out: Path) -> RotateResult:
    """Never revokes the old key unless the new key obtained a token from /v1/agent-mcp."""
    raise NotImplementedError
