"""Compact JWS signing through ``AgentKey``: the one place a JWT is assembled."""

from __future__ import annotations

import base64
import json
from typing import Any

from .._agent_key import AgentKey


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def sign_jwt(key: AgentKey, header: dict[str, Any], claims: dict[str, Any]) -> str:
    """``header.claims.signature``, signed by ``key`` (``header['alg']`` is set from the key)."""
    header = {**header, "alg": key.alg}

    signing_input = f"{_segment(header)}.{_segment(claims)}"
    signature = key.sign(signing_input.encode("ascii"))

    return f"{signing_input}.{b64url(signature)}"


def _segment(value: dict[str, Any]) -> str:
    return b64url(json.dumps(value, separators=(",", ":")).encode("utf-8"))
