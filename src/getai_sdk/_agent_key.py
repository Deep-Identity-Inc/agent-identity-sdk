"""``AgentKey``: an AI agent's key pair, held locally. The one signer for everything it proves."""

from __future__ import annotations

import base64
import contextlib
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from ._errors import InvalidInputError

Alg = Literal["EdDSA", "ES256"]

ALGS: tuple[Alg, ...] = ("EdDSA", "ES256")

_PrivateKey = ed25519.Ed25519PrivateKey | ec.EllipticCurvePrivateKey

_P256_COORDINATE_BYTES = 32


class AgentKey:
    """
    An Ed25519 (``EdDSA``) or EC P-256 (``ES256``) private key.

    The private key never leaves this object except through ``to_pem`` / ``to_file``: only
    ``public_jwk`` is ever sent to getai. ``sign`` returns JWS-ready bytes (for ES256 the raw
    ``r || s``, 64 bytes, not DER), so JWTs and DPoP proofs can use it directly.
    """

    def __init__(self, private_key: _PrivateKey):
        if isinstance(private_key, ed25519.Ed25519PrivateKey):
            self._alg: Alg = "EdDSA"
        elif isinstance(private_key, ec.EllipticCurvePrivateKey) and isinstance(
            private_key.curve, ec.SECP256R1
        ):
            self._alg = "ES256"
        else:
            raise InvalidInputError("The key must be Ed25519 or EC P-256", field="key")

        self._private_key = private_key

    #
    # Creating and loading
    #

    @classmethod
    def generate(cls, alg: Alg = "EdDSA") -> AgentKey:
        if alg == "EdDSA":
            return cls(ed25519.Ed25519PrivateKey.generate())

        if alg == "ES256":
            return cls(ec.generate_private_key(ec.SECP256R1()))

        raise InvalidInputError(f"alg must be one of {', '.join(ALGS)}", field="alg")

    @classmethod
    def from_pem(cls, pem: str | bytes) -> AgentKey:
        """An unencrypted PKCS#8 PEM private key. The algorithm is read from the key."""
        data = pem.encode() if isinstance(pem, str) else pem

        try:
            private_key = serialization.load_pem_private_key(data, password=None)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            # The message is fixed on purpose: never echo anything derived from key material.
            raise InvalidInputError(
                "Not a readable unencrypted PEM private key (Ed25519 or EC P-256)", field="key"
            ) from None

        if not isinstance(private_key, (ed25519.Ed25519PrivateKey, ec.EllipticCurvePrivateKey)):
            raise InvalidInputError("The key must be Ed25519 or EC P-256", field="key")

        return cls(private_key)

    @classmethod
    def from_file(cls, path: str | os.PathLike[str]) -> AgentKey:
        try:
            pem = Path(path).read_bytes()
        except OSError as err:
            raise InvalidInputError(
                f"Can't read the key file {os.fspath(path)}: {err.strerror}", field="key"
            ) from None

        return cls.from_pem(pem)

    @classmethod
    def from_env(cls, name: str = "GETAI_PRIVATE_KEY") -> AgentKey:
        """The variable holds the PEM text."""
        pem = os.environ.get(name)

        if not pem:
            raise InvalidInputError(f"The environment variable {name} is not set", field="key")

        return cls.from_pem(pem)

    #
    # Reading
    #

    @property
    def alg(self) -> Alg:
        return self._alg

    @property
    def public_jwk(self) -> dict[str, Any]:
        """The public key as a JWK. This is what gets registered."""
        return jwk_from_public_key(self._private_key.public_key())

    def to_pem(self) -> str:
        """The private key as an unencrypted PKCS#8 PEM."""
        return self._private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")

    def to_file(self, path: str | os.PathLike[str], *, overwrite: bool = False) -> None:
        """
        Write the PEM to ``path`` with mode 0600. An existing file is refused unless
        ``overwrite=True``: replacing a private key that was never backed up locks the AI
        agent out.
        """
        pem = self.to_pem()
        target = os.fspath(path)

        try:
            if overwrite:
                self._replace_file(target, pem)
            else:
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

                with os.fdopen(descriptor, "w", encoding="ascii") as handle:
                    handle.write(pem)
        except FileExistsError:
            raise InvalidInputError(
                f"{target} already exists. Pick another path.", field="out"
            ) from None
        except OSError as err:
            raise InvalidInputError(
                f"Can't write the key file {target}: {err.strerror}", field="out"
            ) from None

    @staticmethod
    def _replace_file(target: str, pem: str) -> None:
        """
        Replace ``target`` atomically: the new key goes to a 0600 temp file in the same
        directory and is renamed over the old one, so a crash leaves either the old complete
        key or the new complete key, and the new file never has a looser mode than 0600.
        """
        descriptor, temp_path = tempfile.mkstemp(
            prefix=".getai-key-", dir=os.path.dirname(os.path.abspath(target))
        )

        try:
            with os.fdopen(descriptor, "w", encoding="ascii") as handle:
                handle.write(pem)
                handle.flush()
                os.fsync(handle.fileno())

            os.replace(temp_path, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp_path)

            raise

    #
    # Signing
    #

    def sign(self, data: bytes) -> bytes:
        """The JWS signature of ``data``: Ed25519 as is, ES256 as the raw ``r || s``."""
        if isinstance(self._private_key, ed25519.Ed25519PrivateKey):
            return self._private_key.sign(data)

        der = self._private_key.sign(data, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)

        return r.to_bytes(_P256_COORDINATE_BYTES, "big") + s.to_bytes(_P256_COORDINATE_BYTES, "big")

    def __repr__(self) -> str:
        return f"AgentKey(alg={self._alg!r})"


def jwk_from_public_key(
    public_key: ed25519.Ed25519PublicKey | ec.EllipticCurvePublicKey,
) -> dict[str, Any]:
    """The JWK of an Ed25519 or EC P-256 public key."""
    if isinstance(public_key, ed25519.Ed25519PublicKey):
        raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

        return {"kty": "OKP", "crv": "Ed25519", "x": _b64url(raw)}

    if not isinstance(public_key.curve, ec.SECP256R1):
        raise InvalidInputError("The key must be Ed25519 or EC P-256", field="key")

    numbers = public_key.public_numbers()

    return {
        "kty": "EC",
        "crv": "P-256",
        "x": _b64url(numbers.x.to_bytes(_P256_COORDINATE_BYTES, "big")),
        "y": _b64url(numbers.y.to_bytes(_P256_COORDINATE_BYTES, "big")),
    }


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
