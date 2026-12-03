"""
What an AI agent proves to ``/v1/agent-mcp``: the client assertion (RFC 7523 ``private_key_jwt``)
and DPoP proofs (RFC 9449). Pure functions: no I/O, no clock besides ``time.time``.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from urllib.parse import urlsplit, urlunsplit

from .._agent_key import AgentKey
from ._jws import b64url, sign_jwt

CLIENT_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
SCOPE = "agentpay"

# The server accepts assertions up to 300 seconds old; ours are valid for much less.
ASSERTION_LIFETIME_SECONDS = 60


def client_assertion(key: AgentKey, asid: str, issuer: str) -> str:
    """A short-lived JWT naming the AI agent as both issuer and subject, for the token endpoint."""
    now = int(time.time())

    return sign_jwt(
        key,
        {"typ": "JWT"},
        {
            "iss": asid,
            "sub": asid,
            "aud": issuer,
            "iat": now,
            "exp": now + ASSERTION_LIFETIME_SECONDS,
            "jti": _new_jti(),
        },
    )


def dpop_proof(key: AgentKey, method: str, url: str, *, access_token: str | None = None) -> str:
    """
    A single-use proof that the caller holds ``key`` for this method and URL. On a resource
    request ``access_token`` is hashed into ``ath``, tying the proof to that token.
    """
    claims: dict[str, str | int] = {
        "jti": _new_jti(),
        "htm": method.upper(),
        "htu": _strip_query(url),
        "iat": int(time.time()),
    }

    if access_token is not None:
        claims["ath"] = b64url(hashlib.sha256(access_token.encode("ascii")).digest())

    return sign_jwt(key, {"typ": "dpop+jwt", "jwk": key.public_jwk}, claims)


def _new_jti() -> str:
    return uuid.uuid4().hex


def _strip_query(url: str) -> str:
    parts = urlsplit(url)

    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
