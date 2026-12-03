"""Operations on AI agent keys: add, list, revoke."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..._errors import InvalidInputError
from ..._models import Key, KeyList
from .._operation import Operation, build_path

PATH = "getai-agents"

MAX_KEY_LIFETIME = timedelta(days=90)
LABEL_MAX_LENGTH = 80
REASON_MAX_LENGTH = 500

_SUPPORTED_CURVES = {"OKP": "Ed25519", "EC": "P-256"}
_PRIVATE_JWK_MEMBERS = frozenset({"d", "p", "q", "dp", "dq", "qi", "oth", "k"})


def add_key(
    asid: str,
    public_jwk: dict[str, Any],
    *,
    expires_at: datetime | None = None,
    label: str | None = None,
) -> Operation[Key]:
    """POST /getai-agents/:asid/keys. Rejects anything that carries private key material."""
    body: dict[str, Any] = {"public_jwk": validate_public_jwk(public_jwk)}

    if expires_at is not None:
        body["expires_at"] = _format_expiry(expires_at)

    if label is not None:
        body["label"] = _validate_label(label)

    return Operation(method="POST", path=build_path(PATH, asid, "keys"), model=Key, json=body)


def list_keys(asid: str) -> Operation[KeyList]:
    """GET /getai-agents/:asid/keys."""
    return Operation(method="GET", path=build_path(PATH, asid, "keys"), model=KeyList)


def revoke_key(asid: str, kid: str, *, reason: str | None = None) -> Operation[Key]:
    """POST /getai-agents/:asid/keys/:kid/revoke."""
    if reason is not None and len(reason) > REASON_MAX_LENGTH:
        raise InvalidInputError(
            f"reason must be at most {REASON_MAX_LENGTH} characters", field="reason"
        )

    return Operation(
        method="POST",
        path=build_path(PATH, asid, "keys", kid, "revoke"),
        model=Key,
        json={} if reason is None else {"reason": reason},
    )


def validate_public_jwk(public_jwk: dict[str, Any]) -> dict[str, Any]:
    """
    An Ed25519 or EC P-256 public JWK. Anything with private members is refused here, before
    a request exists: the private key must never leave the machine.
    """
    if not isinstance(public_jwk, dict):
        raise InvalidInputError("public_jwk must be an object", field="public_jwk")

    if _PRIVATE_JWK_MEMBERS & public_jwk.keys():
        raise InvalidInputError(
            "public_jwk contains private key material. Pass the public key only.",
            field="public_jwk",
        )

    expected_curve = _SUPPORTED_CURVES.get(public_jwk.get("kty"))  # type: ignore[arg-type]

    if expected_curve is None or public_jwk.get("crv") != expected_curve:
        raise InvalidInputError(
            "public_jwk must be an Ed25519 (OKP) or EC P-256 key", field="public_jwk"
        )

    required = ("x",) if public_jwk["kty"] == "OKP" else ("x", "y")

    for member in required:
        if not isinstance(public_jwk.get(member), str) or not public_jwk[member]:
            raise InvalidInputError(f"public_jwk.{member} is missing", field="public_jwk")

    return dict(public_jwk)


def _validate_label(label: str) -> str:
    if not isinstance(label, str) or not 1 <= len(label) <= LABEL_MAX_LENGTH:
        raise InvalidInputError(f"label must be 1 to {LABEL_MAX_LENGTH} characters", field="label")

    return label


def _format_expiry(expires_at: datetime) -> str:
    if not isinstance(expires_at, datetime):
        raise InvalidInputError("expires_at must be a datetime", field="expires_at")

    if expires_at.tzinfo is None:
        raise InvalidInputError("expires_at must include a time zone", field="expires_at")

    now = datetime.now(timezone.utc)

    if expires_at <= now:
        raise InvalidInputError("expires_at must be in the future", field="expires_at")

    if expires_at > now + MAX_KEY_LIFETIME:
        raise InvalidInputError("A key can't last longer than 90 days", field="expires_at")

    return expires_at.astimezone(timezone.utc).isoformat()
