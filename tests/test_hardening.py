"""Regression checks for the pre-release review: each one is a bug that was found and fixed."""

import base64
import os
import stat
import time
from typing import Any

import httpx
import pytest
import respx

import getai_sdk._attestation as attestation_module
from conftest import ASID, URL
from conftest import make_record as _record
from getai_sdk import AgentKey, AttestationError, GetaiClient, InvalidInputError, verify_attestation
from getai_sdk.internal._agent_auth import ATTESTATION_TYP, body_hash, normalize_target
from getai_sdk.internal._jws import sign_jwt, split_jwt

KEY = AgentKey.generate("EdDSA")


def _claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "asid": ASID,
        "iat": int(time.time()),
        "jti": "j1",
        "htm": "POST",
        "htu": normalize_target(URL),
        "bdh": body_hash(b"{}"),
    }

    return {k: v for k, v in claims.items() if k not in overrides} | {
        k: v for k, v in overrides.items() if v is not ...
    }


def _signed(**overrides: Any) -> str:
    return sign_jwt(KEY, {"typ": ATTESTATION_TYP}, _claims(**overrides))


def _reason(header: Any, monkeypatch, record=None, **kwargs: Any) -> str:
    monkeypatch.setattr(attestation_module, "lookup", lambda asid: record or _record(KEY))

    with pytest.raises(AttestationError) as err:
        verify_attestation(header, method="POST", url=URL, body=b"{}", **kwargs)

    return err.value.reason


@pytest.mark.parametrize("jti", [None, "", 7, ["a"]])
def test_an_attestation_without_a_usable_jti_is_refused(jti, monkeypatch):
    header = sign_jwt(KEY, {"typ": ATTESTATION_TYP}, _claims() | {"jti": jti})

    assert _reason(header, monkeypatch, seen=lambda jti: False) == "malformed"


def test_an_attestation_with_no_jti_is_refused_even_without_seen(monkeypatch):
    claims = _claims()
    del claims["jti"]

    header = sign_jwt(KEY, {"typ": ATTESTATION_TYP}, claims)

    assert _reason(header, monkeypatch) == "malformed"


def test_a_nan_iat_never_counts_as_fresh(monkeypatch):
    # json.dumps writes NaN as a bare token, which a lenient parser would accept.
    header = sign_jwt(KEY, {"typ": ATTESTATION_TYP}, _claims() | {"iat": float("nan")})

    assert _reason(header, monkeypatch) == "malformed"


@pytest.mark.parametrize("max_age", [float("nan"), float("inf"), 0, -1, True, "60"])
def test_a_bad_max_age_is_refused(max_age, monkeypatch):
    monkeypatch.setattr(attestation_module, "lookup", lambda asid: _record(KEY))

    with pytest.raises(InvalidInputError):
        verify_attestation(_signed(), method="POST", url=URL, body=b"{}", max_age=max_age)


@pytest.mark.parametrize("asid", ["../../admin", "x?y=1", "x#", "a/b", "", "a b", "x" * 200])
def test_an_asid_that_is_not_an_identifier_is_refused_before_a_lookup(asid, monkeypatch):
    def boom(asid: str):
        raise AssertionError("looked up")

    monkeypatch.setattr(attestation_module, "lookup", boom)

    with pytest.raises(AttestationError) as err:
        verify_attestation(_signed(asid=asid), method="POST", url=URL, body=b"{}")

    assert err.value.reason == "malformed"


def test_a_record_for_another_asid_is_refused(monkeypatch):
    other = _record(KEY).__class__(**{**_record(KEY).__dict__, "asid": "ASID-AGT-OTHER"})

    assert _reason(_signed(), monkeypatch, record=other) == "unknown_asid"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def test_deeply_nested_json_is_a_malformed_attestation(monkeypatch):
    nested = _b64(b"[" * 5000)

    assert _reason(f"{nested}.{nested}.{nested}", monkeypatch) == "malformed"


@pytest.mark.parametrize("header", [None, b"abc", 7])
def test_a_header_that_is_not_text_is_a_malformed_attestation(header, monkeypatch):
    assert _reason(header, monkeypatch) == "malformed"


def test_json_constants_are_not_accepted():
    segment = _b64(b'{"iat": NaN}')

    with pytest.raises(ValueError):
        split_jwt(f"{_b64(b'{}')}.{segment}.{_b64(b'x')}")


#
# Key file
#


def test_overwriting_a_key_file_is_atomic_and_stays_private(tmp_path):
    path = tmp_path / "agent.pem"

    path.write_text("old")
    os.chmod(path, 0o644)

    key = AgentKey.generate("EdDSA")
    key.to_file(path, overwrite=True)

    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert AgentKey.from_file(path).public_jwk == key.public_jwk
    assert [p.name for p in tmp_path.iterdir()] == ["agent.pem"]


def test_a_key_file_is_not_overwritten_by_default(tmp_path):
    path = tmp_path / "agent.pem"

    AgentKey.generate("EdDSA").to_file(path)

    with pytest.raises(InvalidInputError):
        AgentKey.generate("EdDSA").to_file(path)


#
# Transport errors and defaults
#


def test_a_transport_error_never_quotes_the_failure_text(monkeypatch):
    secret = "sk-super-secret-key"
    monkeypatch.setenv("GETAI_BASE_URL", "https://api.example/v1")

    with respx.mock:
        respx.get("https://api.example/v1/getai-agents/ASID-AGT-1").mock(
            side_effect=httpx.ConnectError(f"boom x-api-key: {secret}")
        )

        client = GetaiClient(api_key=secret, max_retries=0)

        with pytest.raises(Exception) as err:
            client.agents.get("ASID-AGT-1")

    assert secret not in str(err.value)


def test_defaults_are_production_and_the_environment_overrides_them(monkeypatch):
    from getai_sdk.internal._config import resolve_settings
    from getai_sdk.internal._http import DEFAULT_BASE_URL, DEFAULT_MCP_BASE_URL

    assert DEFAULT_BASE_URL == "https://api.deepidv.com/v1"
    assert DEFAULT_MCP_BASE_URL == "https://mcp.deepidv.com"

    monkeypatch.delenv("GETAI_BASE_URL", raising=False)

    assert resolve_settings().base_url == DEFAULT_BASE_URL

    monkeypatch.setenv("GETAI_BASE_URL", "https://dev.example/v1")

    assert resolve_settings().base_url == "https://dev.example/v1"
    assert resolve_settings(base_url="https://explicit.example/v1").base_url.startswith(
        "https://explicit"
    )
