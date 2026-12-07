"""Unit checks for ``AgentKey``: creation, loading, saving and signing."""

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from getai_sdk import AgentKey, InvalidInputError
from getai_sdk.internal._jws import verify_signature


def test_generate_makes_the_requested_algorithm(key):
    assert key.alg in ("EdDSA", "ES256")
    assert AgentKey.generate(key.alg).alg == key.alg


def test_an_unknown_algorithm_is_refused():
    with pytest.raises(InvalidInputError) as err:
        AgentKey.generate("RS256")  # type: ignore[arg-type]

    assert err.value.field == "alg"


def test_the_pem_round_trips(key):
    again = AgentKey.from_pem(key.to_pem())

    assert again.alg == key.alg
    assert again.public_jwk == key.public_jwk
    assert AgentKey.from_pem(key.to_pem().encode()).public_jwk == key.public_jwk


def test_the_public_jwk_has_no_private_part(key):
    assert "d" not in key.public_jwk
    assert key.public_jwk["kty"] in ("OKP", "EC")


def test_signatures_verify_and_are_the_jws_shape(key):
    signature = key.sign(b"data")

    assert verify_signature(key.public_jwk, key.alg, b"data", signature)
    assert not verify_signature(key.public_jwk, key.alg, b"other", signature)

    if key.alg == "ES256":
        assert len(signature) == 64


def test_the_file_round_trips(key, tmp_path):
    path = tmp_path / "k.pem"

    key.to_file(path)

    assert AgentKey.from_file(path).public_jwk == key.public_jwk


def test_a_missing_file_is_an_input_error(tmp_path):
    with pytest.raises(InvalidInputError):
        AgentKey.from_file(tmp_path / "nope.pem")


def test_writing_to_a_missing_directory_is_an_input_error(tmp_path):
    with pytest.raises(InvalidInputError):
        AgentKey.generate().to_file(tmp_path / "no" / "dir" / "k.pem")

    with pytest.raises(InvalidInputError):
        AgentKey.generate().to_file(tmp_path / "no" / "dir" / "k.pem", overwrite=True)


def test_from_env(key, monkeypatch):
    monkeypatch.setenv("GETAI_PRIVATE_KEY", key.to_pem())

    assert AgentKey.from_env().public_jwk == key.public_jwk

    monkeypatch.setenv("MY_KEY", key.to_pem())

    assert AgentKey.from_env("MY_KEY").alg == key.alg


def test_from_env_unset_or_empty_is_refused(monkeypatch):
    monkeypatch.delenv("GETAI_PRIVATE_KEY", raising=False)

    with pytest.raises(InvalidInputError):
        AgentKey.from_env()

    monkeypatch.setenv("GETAI_PRIVATE_KEY", "")

    with pytest.raises(InvalidInputError):
        AgentKey.from_env()


@pytest.mark.parametrize(
    "pem", ["", "not a pem", "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"]
)
def test_garbage_is_not_a_key_and_the_message_is_fixed(pem):
    with pytest.raises(InvalidInputError) as err:
        AgentKey.from_pem(pem)

    assert "AAAA" not in str(err.value)


def test_an_encrypted_pem_is_refused():
    private = ec.generate_private_key(ec.SECP256R1())
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"pw"),
    )

    with pytest.raises(InvalidInputError):
        AgentKey.from_pem(pem)


def test_other_key_types_and_curves_are_refused():
    rsa_pem = rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    p384 = ec.generate_private_key(ec.SECP384R1())

    with pytest.raises(InvalidInputError):
        AgentKey.from_pem(rsa_pem)

    with pytest.raises(InvalidInputError):
        AgentKey(p384)


def test_the_repr_and_str_never_show_the_key(key):
    for text in (repr(key), str(key)):
        assert "PRIVATE" not in text
        assert key.to_pem().splitlines()[1] not in text
