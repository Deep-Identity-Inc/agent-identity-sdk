"""Offline checks for signing and verifying ``X-UAIIP-Attestation`` (no network, no mcp)."""

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest

import getai_sdk._attestation as attestation_module
from getai_sdk import (
    AgentIdentity,
    AgentKey,
    AgentRecord,
    AttestationError,
    RecordKey,
    async_verify_attestation,
    verify_attestation,
)
from getai_sdk.internal._agent_auth import ATTESTATION_HEADER, attestation, body_hash
from getai_sdk.internal._jws import sign_jwt

ASID = "ASID-AGT-TEST"
URL = "https://tool.example/api/run"


def _record(
    key: AgentKey,
    *,
    status: Any = "active",
    key_status: str = "active",
    expires_in_days: int = 30,
    revoked: bool = False,
) -> AgentRecord:
    now = datetime.now(timezone.utc)

    return AgentRecord(
        asid=ASID,
        kind="key",
        status=status,
        status_changed_at=None,
        verified=True,
        verified_at=now,
        created_at=now,
        name="test",
        keys=[
            RecordKey(
                kid="kid1",
                alg=key.alg,
                public_jwk=key.public_jwk,
                status=key_status,
                expires_at=now + timedelta(days=expires_in_days),
                revoked_at=now if revoked else None,
            )
        ],
    )


@pytest.fixture(params=["EdDSA", "ES256"])
def key(request: pytest.FixtureRequest) -> AgentKey:
    return AgentKey.generate(request.param)


def _use(monkeypatch: pytest.MonkeyPatch, record: AgentRecord | None) -> None:
    monkeypatch.setattr(attestation_module, "lookup", lambda asid: record)

    async def fake(asid: str) -> AgentRecord | None:
        return record

    monkeypatch.setattr(attestation_module, "async_lookup", fake)


def _header(key: AgentKey, method: str = "POST", url: str = URL, body: bytes = b"{}") -> str:
    return attestation(key, ASID, method, url, body)


def _reason(header: str, **overrides: Any) -> str:
    args: dict[str, Any] = {"method": "POST", "url": URL, "body": b"{}"} | overrides

    with pytest.raises(AttestationError) as err:
        verify_attestation(header, **args)

    return err.value.reason


def test_a_signed_request_verifies(key, monkeypatch):
    _use(monkeypatch, _record(key))

    record = verify_attestation(_header(key), method="post", url=URL, body=b"{}")

    assert record.asid == ASID


def test_async_verify(key, monkeypatch):
    _use(monkeypatch, _record(key))

    record = asyncio.run(async_verify_attestation(_header(key), method="POST", url=URL, body=b"{}"))

    assert record.asid == ASID


def test_url_forms_of_one_request_all_match(key, monkeypatch):
    _use(monkeypatch, _record(key))

    header = _header(key, url="HTTPS://Tool.Example:443/api/run?x=1#frag")

    verify_attestation(header, method="POST", url="https://tool.example/api/run", body=b"{}")


@pytest.mark.parametrize(
    "signed, received",
    [
        ("https://tool.example/a%20b/c", "https://tool.example/a b/c"),
        ("https://tool.example/caf%C3%A9", "https://tool.example/café"),
        ("https://tool.example/%7Euser", "https://tool.example/~user"),
        ("https://tool.example/a%2Fb", "https://tool.example/a/b"),
        ("https://tool.example", "https://tool.example/"),
        ("http://tool.example:80/x?a=1", "http://TOOL.example/x"),
        ("https://[::1]:8443/x", "https://[::1]:8443/x"),
    ],
)
def test_the_forms_a_framework_gives_one_url_all_match(signed, received, key, monkeypatch):
    _use(monkeypatch, _record(key))

    verify_attestation(_header(key, url=signed), method="POST", url=received, body=b"{}")


def test_a_different_path_is_still_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))

    assert _reason(
        _header(key, url="https://tool.example/a%20b"), url="https://tool.example/a"
    ) == ("wrong_target")


def test_a_different_body_url_or_method_is_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))
    header = _header(key)

    assert _reason(header, body=b'{"a":1}') == "body_mismatch"
    assert _reason(header, url="https://other.example/api/run") == "wrong_target"
    assert _reason(header, method="GET") == "wrong_target"


def test_an_old_or_future_attestation_is_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))
    now = int(time.time())

    def at(issued: int) -> str:
        claims = {"asid": ASID, "iat": issued, "jti": "j", "htm": "POST", "htu": URL}
        claims["bdh"] = body_hash(b"{}")

        return sign_jwt(key, {"typ": "uaiip-attest+jwt"}, claims)

    assert _reason(at(now - 3600)) == "stale"
    assert _reason(at(now + 3600)) == "stale"

    verify_attestation(at(now), method="POST", url=URL, body=b"{}")


def test_a_signature_from_another_key_is_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))

    assert _reason(_header(AgentKey.generate(key.alg))) == "bad_signature"


def test_a_tampered_claim_is_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))
    head, claims, signature = _header(key).split(".")

    assert _reason(f"{head}.{claims[:-2]}AA.{signature}") in {"bad_signature", "malformed"}


def test_a_key_of_the_other_algorithm_is_refused(monkeypatch):
    signer = AgentKey.generate("EdDSA")
    other = AgentKey.generate("ES256")

    _use(monkeypatch, _record(other))

    assert _reason(_header(signer)) == "bad_signature"


@pytest.mark.parametrize(
    "record_args, reason",
    [
        ({"key_status": "revoked", "revoked": True}, "no_usable_key"),
        ({"key_status": "expired"}, "no_usable_key"),
        ({"expires_in_days": -1}, "no_usable_key"),
        ({"status": "suspended"}, "not_active"),
        ({"status": "revoked"}, "not_active"),
    ],
)
def test_an_agent_or_key_that_is_not_usable_is_refused(record_args, reason, monkeypatch):
    signer = AgentKey.generate()

    _use(monkeypatch, _record(signer, **record_args))

    assert _reason(_header(signer)) == reason


def test_an_unknown_asid_is_refused(key, monkeypatch):
    _use(monkeypatch, None)

    assert _reason(_header(key)) == "unknown_asid"


def test_garbage_is_refused(monkeypatch):
    _use(monkeypatch, None)

    assert _reason("not-a-jws") == "malformed"
    assert _reason("a.b.c") == "malformed"
    assert _reason("") == "malformed"


def test_a_jws_of_the_wrong_type_is_refused(key, monkeypatch):
    _use(monkeypatch, _record(key))

    other = sign_jwt(key, {"typ": "dpop+jwt"}, {"asid": ASID})

    assert _reason(other) == "wrong_type"


def test_seen_refuses_a_replay(key, monkeypatch):
    _use(monkeypatch, _record(key))
    header = _header(key)
    used: set[str] = set()

    def seen(jti: str) -> bool:
        if jti in used:
            return True

        used.add(jti)

        return False

    verify_attestation(header, method="POST", url=URL, body=b"{}", seen=seen)

    with pytest.raises(AttestationError) as err:
        verify_attestation(header, method="POST", url=URL, body=b"{}", seen=seen)

    assert err.value.reason == "replayed"


#
# Signing through an HTTP client
#


def _identity(key: AgentKey) -> AgentIdentity:
    return AgentIdentity(ASID, key, base_url="https://mcp.example.test")


def test_attestation_auth_signs_for_any_host_and_never_sends_a_token(key, monkeypatch):
    _use(monkeypatch, _record(key))
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)

        return httpx.Response(200)

    with httpx.Client(
        transport=httpx.MockTransport(handler), auth=_identity(key).attestation_auth()
    ) as http:
        http.post(URL + "?page=2", content=b'{"a":1}')

    request = seen_requests[0]

    assert "authorization" not in request.headers
    assert "dpop" not in request.headers

    verify_attestation(request.headers[ATTESTATION_HEADER], method="POST", url=URL, body=b'{"a":1}')


def test_attestation_auth_async_and_streamed_body(key, monkeypatch):
    _use(monkeypatch, _record(key))
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)

        return httpx.Response(200)

    async def chunks():
        yield b'{"a":'
        yield b"1}"

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), auth=_identity(key).attestation_auth()
        ) as http:
            await http.post(URL, content=chunks())

    asyncio.run(run())

    verify_attestation(
        seen_requests[0].headers[ATTESTATION_HEADER], method="POST", url=URL, body=b'{"a":1}'
    )


def test_attest_matches_what_the_verifier_wants(key, monkeypatch):
    _use(monkeypatch, _record(key))

    header = _identity(key).attest("GET", URL)

    verify_attestation(header, method="GET", url=URL)


def test_an_unknown_library_is_refused(key):
    with pytest.raises(Exception, match="library"):
        _identity(key).attestation_auth("requests")  # type: ignore[call-overload]
