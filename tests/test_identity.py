"""``AgentIdentity``: token requests, caching, DPoP, the auth flow and its errors (httpx mocked)."""

import json
import threading
import time
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from getai_sdk import (
    AgentIdentity,
    AgentKey,
    APIError,
    AuthenticationError,
    InvalidInputError,
    RateLimitError,
    TransportError,
)
from getai_sdk.internal._jws import b64url_decode, split_jwt

ORIGIN = "https://mcp.example"
RESOURCE = f"{ORIGIN}/v1/agent-mcp"
TOKEN_URL = f"{RESOURCE}/oauth/token"
ASID = "ASID-AGT-1"


def _token(value: str = "tok-1", expires_in: int = 600) -> httpx.Response:
    return httpx.Response(200, json={"access_token": value, "expires_in": expires_in})


def _identity(key: AgentKey, **kwargs) -> AgentIdentity:
    return AgentIdentity(ASID, key, base_url=ORIGIN, **kwargs)


def _form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


#
# Construction
#


def test_asid_and_key_are_checked(key):
    with pytest.raises(InvalidInputError):
        AgentIdentity("", key)

    with pytest.raises(InvalidInputError):
        AgentIdentity(ASID, "not a key")  # type: ignore[arg-type]


def test_urls_come_from_the_base_url_and_can_be_overridden(key, monkeypatch):
    assert _identity(key).resource_url == RESOURCE
    assert AgentIdentity(ASID, key, base_url=f"{ORIGIN}/").resource_url == RESOURCE
    assert (
        AgentIdentity(ASID, key, resource_url="https://other/x/").resource_url == "https://other/x"
    )

    monkeypatch.setenv("GETAI_MCP_BASE_URL", "https://env.example")

    assert AgentIdentity(ASID, key).resource_url == "https://env.example/v1/agent-mcp"
    assert AgentIdentity(ASID, key, base_url=ORIGIN).resource_url == RESOURCE


def test_the_repr_has_no_key_material(key):
    assert repr(_identity(key)) == f"AgentIdentity(asid='{ASID}', dpop=True)"


#
# Tokens
#


@respx.mock
def test_the_token_request_is_a_signed_client_credentials_grant(key):
    route = respx.post(TOKEN_URL).mock(return_value=_token())

    assert _identity(key).token() == "tok-1"

    request = route.calls.last.request
    form = _form(request)

    assert form["grant_type"] == "client_credentials"
    assert form["resource"] == RESOURCE
    assert form["client_assertion_type"].endswith("jwt-bearer")

    header, claims, *_ = split_jwt(form["client_assertion"])

    assert header["alg"] == key.alg and claims["iss"] == ASID and claims["sub"] == ASID
    assert claims["aud"] == f"{RESOURCE}/oauth"

    proof_header, proof_claims, *_ = split_jwt(request.headers["DPoP"])

    assert proof_header["typ"] == "dpop+jwt" and proof_claims["htm"] == "POST"
    assert proof_claims["htu"] == TOKEN_URL
    assert "d" not in proof_header.get("jwk", {})


@respx.mock
def test_without_dpop_no_proof_is_sent(key):
    route = respx.post(TOKEN_URL).mock(return_value=_token())

    _identity(key, dpop=False).token()

    assert "dpop" not in route.calls.last.request.headers


@respx.mock
def test_a_fresh_token_is_reused_and_an_old_one_is_renewed(key, monkeypatch):
    route = respx.post(TOKEN_URL).mock(side_effect=[_token("a"), _token("b")])
    identity = _identity(key)

    assert identity.token() == "a" and identity.token() == "a"
    assert route.call_count == 1

    now = time.monotonic()
    monkeypatch.setattr("getai_sdk._identity.time.monotonic", lambda: now + 10_000)

    assert identity.token() == "b"
    assert route.call_count == 2


@respx.mock
def test_the_token_is_renewed_before_it_expires(key, monkeypatch):
    respx.post(TOKEN_URL).mock(return_value=_token(expires_in=100))
    now = time.monotonic()
    monkeypatch.setattr("getai_sdk._identity.time.monotonic", lambda: now)

    identity = _identity(key)
    identity.token()

    monkeypatch.setattr("getai_sdk._identity.time.monotonic", lambda: now + 79)

    assert identity._token is not None and identity._token.is_fresh()

    monkeypatch.setattr("getai_sdk._identity.time.monotonic", lambda: now + 81)

    assert not identity._token.is_fresh()


@respx.mock
def test_threads_share_one_token_request(key):
    route = respx.post(TOKEN_URL).mock(return_value=_token())
    identity = _identity(key)
    seen: list[str] = []

    threads = [threading.Thread(target=lambda: seen.append(identity.token())) for _ in range(8)]

    for t in threads:
        t.start()

    for t in threads:
        t.join()

    assert seen == ["tok-1"] * 8 and route.call_count == 1


@respx.mock
async def test_async_token_is_fetched_once_and_cached(key):
    route = respx.post(TOKEN_URL).mock(return_value=_token())
    identity = _identity(key)

    assert await identity.atoken() == "tok-1"
    assert await identity.atoken() == "tok-1"
    assert route.call_count == 1


@respx.mock
@pytest.mark.parametrize(
    "response, cls",
    [
        (
            httpx.Response(401, json={"error": "invalid_client", "error_description": "bad"}),
            AuthenticationError,
        ),
        (httpx.Response(400, json={"error": "invalid_request"}), AuthenticationError),
        (httpx.Response(429, headers={"retry-after": "4"}, json={}), RateLimitError),
        (httpx.Response(503, json={}), APIError),
        (httpx.Response(500, text="boom"), APIError),
    ],
)
def test_a_refused_token_request_is_an_sdk_error(key, response, cls):
    respx.post(TOKEN_URL).mock(return_value=response)

    with pytest.raises(cls) as err:
        _identity(key).token()

    assert type(err.value) is cls


@respx.mock
def test_the_dpop_required_error_says_what_to_do(key):
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            400, json={"error": "invalid_request", "error_description": "dpop_required"}
        )
    )

    with pytest.raises(AuthenticationError, match="dpop=True"):
        _identity(key, dpop=False).token()


@respx.mock
@pytest.mark.parametrize(
    "body",
    [
        b"nope",
        b"{}",
        b'{"access_token": "", "expires_in": 5}',
        b'{"access_token": "t", "expires_in": 0}',
        b'{"access_token": "t", "expires_in": "soon"}',
        b'{"access_token": 5, "expires_in": 5}',
    ],
)
def test_a_malformed_token_response_is_a_transport_error(key, body):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, content=body))

    with pytest.raises(TransportError):
        _identity(key).token()


@respx.mock
def test_an_unreachable_token_endpoint_is_a_transport_error_without_details(key):
    respx.post(TOKEN_URL).mock(side_effect=httpx.ConnectError("secret-host-detail"))

    with pytest.raises(TransportError) as err:
        _identity(key).token()

    assert "secret-host-detail" not in str(err.value)


#
# Authenticating MCP requests
#


@respx.mock
def test_a_dpop_bound_request_carries_the_token_and_a_proof(key):
    respx.post(TOKEN_URL).mock(return_value=_token("tok-1"))
    mcp = respx.post(RESOURCE).mock(return_value=httpx.Response(200, json={}))

    with httpx.Client(auth=_identity(key).httpx_auth()) as client:
        client.post(RESOURCE, json={})

    request = mcp.calls.last.request

    assert request.headers["authorization"] == "DPoP tok-1"

    _, claims, *_ = split_jwt(request.headers["dpop"])

    assert claims["htm"] == "POST" and claims["htu"] == RESOURCE and "ath" in claims


@respx.mock
def test_without_dpop_the_token_is_a_bearer_token(key):
    respx.post(TOKEN_URL).mock(return_value=_token("tok-1"))
    mcp = respx.post(RESOURCE).mock(return_value=httpx.Response(200, json={}))

    with httpx.Client(auth=_identity(key, dpop=False).httpx_auth()) as client:
        client.post(RESOURCE, json={})

    assert mcp.calls.last.request.headers["authorization"] == "Bearer tok-1"
    assert "dpop" not in mcp.calls.last.request.headers


@respx.mock
def test_a_401_renews_the_token_and_retries_once(key):
    token = respx.post(TOKEN_URL).mock(side_effect=[_token("old"), _token("new")])
    mcp = respx.post(RESOURCE).mock(side_effect=[httpx.Response(401), httpx.Response(200, json={})])

    with httpx.Client(auth=_identity(key).httpx_auth()) as client:
        assert client.post(RESOURCE, json={}).status_code == 200

    assert token.call_count == 2
    assert [c.request.headers["authorization"] for c in mcp.calls] == ["DPoP old", "DPoP new"]


@respx.mock
def test_a_second_401_is_returned_not_retried_forever(key):
    respx.post(TOKEN_URL).mock(side_effect=[_token("a"), _token("b")])
    mcp = respx.post(RESOURCE).mock(return_value=httpx.Response(401))

    with httpx.Client(auth=_identity(key).httpx_auth()) as client:
        assert client.post(RESOURCE, json={}).status_code == 401

    assert mcp.call_count == 2


@respx.mock
def test_the_token_never_goes_to_another_host(key):
    respx.post(TOKEN_URL).mock(return_value=_token())
    other = respx.post("https://evil.example/x").mock(return_value=httpx.Response(200))

    with (
        httpx.Client(auth=_identity(key).httpx_auth()) as client,
        pytest.raises(Exception, match="different host"),
    ):
        client.post("https://evil.example/x", json={})

    assert not other.called


@respx.mock
async def test_the_async_flow_signs_and_retries(key):
    token = respx.post(TOKEN_URL).mock(side_effect=[_token("old"), _token("new")])
    mcp = respx.post(RESOURCE).mock(side_effect=[httpx.Response(401), httpx.Response(200, json={})])

    async with httpx.AsyncClient(auth=_identity(key).httpx_auth()) as client:
        assert (await client.post(RESOURCE, json={})).status_code == 200

    assert token.call_count == 2 and mcp.call_count == 2


def test_an_unknown_http_library_is_refused(key):
    identity = _identity(key)

    with pytest.raises(InvalidInputError):
        identity.httpx_auth("requests")  # type: ignore[call-overload]

    with pytest.raises(InvalidInputError):
        identity.attestation_auth("requests")  # type: ignore[call-overload]


def test_the_auth_repr_names_the_asid_only(key):
    assert repr(_identity(key).httpx_auth()) == f"_AgentAuth(asid='{ASID}')"
    assert "tok" not in repr(_identity(key).attestation_auth())


@respx.mock
def test_the_attestation_goes_to_any_host_and_carries_no_token(key):
    route = respx.post("https://tool.example/run").mock(return_value=httpx.Response(200))

    with httpx.Client(auth=_identity(key).attestation_auth()) as client:
        client.post("https://tool.example/run", content=b"{}")

    headers = route.calls.last.request.headers
    _, claims, *_ = split_jwt(headers["x-uaiip-attestation"])

    assert "authorization" not in headers
    assert claims["asid"] == ASID and claims["htm"] == "POST"
    assert json.loads(b64url_decode("e30")) == {}
