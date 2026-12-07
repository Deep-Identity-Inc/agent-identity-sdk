"""Checking an ``X-UAIIP-Attestation`` header: what a tool provider does with an AI agent's call."""

from __future__ import annotations

import hmac
import math
import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from ._errors import AttestationError, InvalidInputError
from ._lookup import async_lookup, lookup
from ._models.lookup import AgentRecord, RecordKey
from .internal._agent_auth import ATTESTATION_TYP, body_hash, normalize_target
from .internal._jws import split_jwt, verify_signature

DEFAULT_MAX_AGE_SECONDS = 60.0

# How far ahead of our clock a signature may be dated, for clocks that disagree a little.
CLOCK_SKEW_SECONDS = 5.0


# An ASID is an identifier, never a path: this is checked before it is used to look anything up.
_ASID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


class _Parsed:
    def __init__(self, header: str):
        if not isinstance(header, str):
            raise AttestationError("The attestation is not a compact JWS", reason="malformed")

        try:
            self.header, self.claims, self.signing_input, self.signature = split_jwt(header.strip())
        except ValueError:
            raise AttestationError(
                "The attestation is not a compact JWS", reason="malformed"
            ) from None

        if self.header.get("typ") != ATTESTATION_TYP:
            raise AttestationError("The attestation has the wrong type", reason="wrong_type")

        asid = self.claims.get("asid")

        if not isinstance(asid, str) or not _ASID_PATTERN.fullmatch(asid):
            raise AttestationError("The attestation names no AI agent", reason="malformed")

        jti = self.claims.get("jti")

        if not isinstance(jti, str) or not jti:
            raise AttestationError("The attestation has no single-use id", reason="malformed")

        self.asid: str = asid


def verify_attestation(
    header: str,
    *,
    method: str,
    url: str,
    body: bytes = b"",
    max_age: float = DEFAULT_MAX_AGE_SECONDS,
    seen: Callable[[str], bool] | None = None,
) -> AgentRecord:
    """
    Check the ``X-UAIIP-Attestation`` header of a request you received, and return the
    ``AgentRecord`` of the AI agent that signed it. ``method``, ``url`` and ``body`` are the
    request's own: the URL as the caller used it, and the exact body bytes. Raises
    ``AttestationError`` (see its ``reason``) when the header doesn't verify.

    ``seen(jti)`` is called with the attestation's single-use id and returns True if you have
    already accepted it; it is how a replay inside ``max_age`` is refused.
    """
    _check_max_age(max_age)

    parsed = _Parsed(header)
    record = lookup(parsed.asid)

    return _check(parsed, record, method, url, body, max_age, seen)


async def async_verify_attestation(
    header: str,
    *,
    method: str,
    url: str,
    body: bytes = b"",
    max_age: float = DEFAULT_MAX_AGE_SECONDS,
    seen: Callable[[str], bool] | None = None,
) -> AgentRecord:
    """``verify_attestation``, async."""
    _check_max_age(max_age)

    parsed = _Parsed(header)
    record = await async_lookup(parsed.asid)

    return _check(parsed, record, method, url, body, max_age, seen)


def _check_max_age(max_age: float) -> None:
    if isinstance(max_age, bool) or not isinstance(max_age, (int, float)):
        raise InvalidInputError("max_age must be a number of seconds", field="max_age")

    if not math.isfinite(max_age) or max_age <= 0:
        raise InvalidInputError("max_age must be finite and greater than 0", field="max_age")


def _check(
    parsed: _Parsed,
    record: AgentRecord | None,
    method: str,
    url: str,
    body: bytes,
    max_age: float,
    seen: Callable[[str], bool] | None,
) -> AgentRecord:
    if record is None:
        raise AttestationError("No AI agent has this ASID", reason="unknown_asid")

    if record.status != "active":
        raise AttestationError(f"The AI agent is {record.status}", reason="not_active")

    if record.asid != parsed.asid:
        raise AttestationError("The record is not for the AI agent named", reason="unknown_asid")

    claims = parsed.claims

    if claims.get("htm") != method.upper() or claims.get("htu") != normalize_target(url):
        raise AttestationError(
            "The attestation was made for a different request", reason="wrong_target"
        )

    claimed_hash = claims.get("bdh")

    if not isinstance(claimed_hash, str) or not hmac.compare_digest(
        claimed_hash.encode("utf-8"), body_hash(body).encode("ascii")
    ):
        raise AttestationError("The body is not the one that was signed", reason="body_mismatch")

    issued_at = claims.get("iat")
    now = time.time()

    if (
        not isinstance(issued_at, (int, float))
        or isinstance(issued_at, bool)
        or not math.isfinite(issued_at)
        or not (now - max_age <= issued_at <= now + CLOCK_SKEW_SECONDS)
    ):
        raise AttestationError("The attestation is not recent", reason="stale")

    keys = _usable_keys(record)

    if not keys:
        raise AttestationError("The AI agent has no active key", reason="no_usable_key")

    if not _verifies(parsed, keys):
        raise AttestationError(
            "The signature matches none of the AI agent's keys", reason="bad_signature"
        )

    if seen is not None and seen(parsed.claims["jti"]):
        raise AttestationError("The attestation was already used", reason="replayed")

    return record


def _usable_keys(record: AgentRecord) -> list[RecordKey]:
    now = datetime.now(timezone.utc)

    return [
        key
        for key in record.keys or []
        if key.status == "active" and key.revoked_at is None and key.expires_at > now
    ]


def _verifies(parsed: _Parsed, keys: list[RecordKey]) -> bool:
    alg: Any = parsed.header.get("alg")

    return any(
        key.alg == alg
        and verify_signature(key.public_jwk, key.alg, parsed.signing_input, parsed.signature)
        for key in keys
    )
