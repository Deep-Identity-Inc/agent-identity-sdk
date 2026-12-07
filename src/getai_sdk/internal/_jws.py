"""Compact JWS signing through ``AgentKey``: the one place a JWT is assembled."""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from .._agent_key import AgentKey

_P256_COORDINATE_BYTES = 32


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


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _refuse_constant(name: str) -> Any:
    """``NaN`` and ``Infinity`` are not JSON: refuse them rather than let them through."""
    raise ValueError(name)


def split_jwt(token: str) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
    """
    ``(header, claims, signing_input, signature)`` of a compact JWS. Raises ``ValueError`` if
    the token isn't one: nothing about the token is put in the message.
    """
    parts = token.split(".")

    if len(parts) != 3 or not all(parts):
        raise ValueError("not a compact JWS")

    try:
        header = json.loads(b64url_decode(parts[0]), parse_constant=_refuse_constant)
        claims = json.loads(b64url_decode(parts[1]), parse_constant=_refuse_constant)
        signature = b64url_decode(parts[2])
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
    except (ValueError, UnicodeError, RecursionError):
        # RecursionError: deeply nested JSON from an attacker must not escape as a crash.
        raise ValueError("not a compact JWS") from None

    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise ValueError("not a compact JWS")

    return header, claims, signing_input, signature


def verify_signature(jwk: dict[str, Any], alg: str, signing_input: bytes, signature: bytes) -> bool:
    """Whether ``signature`` is ``jwk``'s signature of ``signing_input`` with ``alg``."""
    try:
        if alg == "EdDSA" and jwk.get("kty") == "OKP" and jwk.get("crv") == "Ed25519":
            ed25519.Ed25519PublicKey.from_public_bytes(b64url_decode(jwk["x"])).verify(
                signature, signing_input
            )

            return True

        if alg == "ES256" and jwk.get("kty") == "EC" and jwk.get("crv") == "P-256":
            if len(signature) != 2 * _P256_COORDINATE_BYTES:
                return False

            numbers = ec.EllipticCurvePublicNumbers(
                int.from_bytes(b64url_decode(jwk["x"]), "big"),
                int.from_bytes(b64url_decode(jwk["y"]), "big"),
                ec.SECP256R1(),
            )
            half = _P256_COORDINATE_BYTES
            der = encode_dss_signature(
                int.from_bytes(signature[:half], "big"), int.from_bytes(signature[half:], "big")
            )

            numbers.public_key().verify(der, signing_input, ec.ECDSA(hashes.SHA256()))

            return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False

    return False
