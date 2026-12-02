"""Operations on AI agent keys: add, list, revoke."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..._models import Key, KeyList
from .._operation import Operation


def add_key(
    asid: str,
    public_jwk: dict[str, Any],
    *,
    expires_at: datetime | None = None,
    label: str | None = None,
) -> Operation[Key]:
    """POST /getai-agents/:asid/keys. Rejects anything that carries private key material."""
    raise NotImplementedError


def list_keys(asid: str) -> Operation[KeyList]:
    """GET /getai-agents/:asid/keys."""
    raise NotImplementedError


def revoke_key(asid: str, kid: str, *, reason: str | None = None) -> Operation[Key]:
    """POST /getai-agents/:asid/keys/:kid/revoke."""
    raise NotImplementedError
