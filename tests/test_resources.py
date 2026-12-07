"""Each resource method sends the right request and parses the answer (httpx mocked)."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from getai_sdk import AgentKey, AsyncGetaiClient, GetaiClient, InvalidInputError, TransportError

BASE = "https://api.example/v1"

AGENT = {
    "asid": "ASID-AGT-1",
    "name": "bot",
    "description": None,
    "status": "active",
    "require_dpop": True,
    "self_asserted": None,
    "active_key_count": 1,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
    "suspended_at": None,
    "revoked_at": None,
}

KEY = {
    "kid": "k1",
    "alg": "EdDSA",
    "status": "active",
    "public_jwk": {"kty": "OKP", "crv": "Ed25519", "x": "abc"},
    "label": None,
    "expires_at": "2027-01-01T00:00:00Z",
    "revoked_at": None,
}


@pytest.fixture
def client():
    with GetaiClient(api_key="k", base_url=BASE) as client:
        yield client


def _body(route) -> dict:
    return json.loads(route.calls.last.request.content)


#
# Agents
#


@respx.mock
def test_register_posts_the_body_with_an_idempotency_key(client):
    route = respx.post(f"{BASE}/getai-agents").mock(return_value=httpx.Response(201, json=AGENT))

    agent = client.agents.register("  bot ", description="d", self_asserted={"vendor": "acme"})

    request = route.calls.last.request

    assert agent.asid == "ASID-AGT-1"
    assert _body(route) == {"name": "bot", "description": "d", "self_asserted": {"vendor": "acme"}}
    assert request.headers["idempotency-key"]


@respx.mock
def test_register_with_only_a_name_sends_only_the_name(client):
    route = respx.post(f"{BASE}/getai-agents").mock(return_value=httpx.Response(201, json=AGENT))

    client.agents.register("bot")

    assert _body(route) == {"name": "bot"}


def test_register_refuses_bad_input_before_any_request(client):
    with respx.mock:
        with pytest.raises(InvalidInputError):
            client.agents.register("")

        assert not respx.calls


@respx.mock
def test_get_quotes_the_asid(client):
    route = respx.get(f"{BASE}/getai-agents/a%2Fb").mock(
        return_value=httpx.Response(200, json=AGENT)
    )

    client.agents.get("a/b")

    assert route.called


@respx.mock
@pytest.mark.parametrize(
    "call, path, body",
    [
        (lambda c: c.agents.suspend("A", reason="why"), "suspend", {"reason": "why"}),
        (lambda c: c.agents.suspend("A"), "suspend", {}),
        (lambda c: c.agents.resume("A"), "resume", {}),
        (lambda c: c.agents.revoke("A", reason="gone"), "revoke", {"reason": "gone"}),
    ],
)
def test_state_changes_post_to_their_own_route(client, call, path, body):
    route = respx.post(f"{BASE}/getai-agents/A/{path}").mock(
        return_value=httpx.Response(200, json=AGENT)
    )

    call(client)

    assert _body(route) == body


@respx.mock
def test_list_follows_the_cursor_across_pages_and_passes_filters(client):
    second = AGENT | {"asid": "ASID-AGT-2"}
    route = respx.get(f"{BASE}/getai-agents").mock(
        side_effect=[
            httpx.Response(200, json={"items": [AGENT], "next_cursor": "c1"}),
            httpx.Response(200, json={"items": [second], "next_cursor": None}),
        ]
    )

    asids = [a.asid for a in client.agents.list(status="active", limit=1)]

    first, last = route.calls[0].request.url, route.calls[1].request.url

    assert asids == ["ASID-AGT-1", "ASID-AGT-2"]
    assert first.params["status"] == "active" and first.params["limit"] == "1"
    assert "cursor" not in first.params and last.params["cursor"] == "c1"


@respx.mock
def test_list_makes_no_request_until_it_is_read(client):
    route = respx.get(f"{BASE}/getai-agents").mock(
        return_value=httpx.Response(200, json={"items": [], "next_cursor": None})
    )

    result = client.agents.list()

    assert not route.called

    assert list(result) == []
    assert route.called


@respx.mock
def test_a_repeated_cursor_is_a_transport_error(client):
    respx.get(f"{BASE}/getai-agents").mock(
        return_value=httpx.Response(200, json={"items": [AGENT], "next_cursor": "same"})
    )

    with pytest.raises(TransportError):
        list(client.agents.list())


#
# Keys
#


@respx.mock
def test_add_key_sends_the_public_jwk_and_expiry(client):
    route = respx.post(f"{BASE}/getai-agents/A/keys").mock(
        return_value=httpx.Response(201, json=KEY)
    )
    jwk = AgentKey.generate().public_jwk
    expires = datetime.now(timezone.utc) + timedelta(days=30)

    key = client.keys.add("A", jwk, expires_at=expires, label="main")

    assert key.kid == "k1"
    assert _body(route)["public_jwk"] == jwk and _body(route)["label"] == "main"
    assert datetime.fromisoformat(_body(route)["expires_at"]) == expires


@respx.mock
def test_add_key_without_expiry_sends_none(client):
    route = respx.post(f"{BASE}/getai-agents/A/keys").mock(
        return_value=httpx.Response(201, json=KEY)
    )

    client.keys.add("A", AgentKey.generate().public_jwk)

    assert set(_body(route)) == {"public_jwk"}


@pytest.mark.parametrize(
    "jwk",
    [
        "x",
        {"kty": "OKP", "crv": "Ed25519", "x": "a", "d": "private"},
        {"kty": "RSA", "crv": "x", "x": "a"},
        {"kty": "OKP", "crv": "P-256", "x": "a"},
        {"kty": "OKP", "crv": "Ed25519"},
        {"kty": "EC", "crv": "P-256", "x": "a"},
    ],
)
def test_a_private_or_unsupported_jwk_never_leaves_the_machine(client, jwk):
    with respx.mock:
        with pytest.raises(InvalidInputError):
            client.keys.add("A", jwk)

        assert not respx.calls


@pytest.mark.parametrize(
    "kwargs",
    [
        {"label": ""},
        {"label": "x" * 81},
        {"expires_at": datetime.now() + timedelta(days=1)},
        {"expires_at": datetime.now(timezone.utc) - timedelta(days=1)},
        {"expires_at": datetime.now(timezone.utc) + timedelta(days=91)},
        {"expires_at": "tomorrow"},
    ],
)
def test_bad_label_or_expiry_is_refused_before_a_request(client, kwargs):
    with respx.mock:
        with pytest.raises(InvalidInputError):
            client.keys.add("A", AgentKey.generate().public_jwk, **kwargs)

        assert not respx.calls


@respx.mock
def test_list_and_revoke_keys(client):
    respx.get(f"{BASE}/getai-agents/A/keys").mock(
        return_value=httpx.Response(200, json={"items": [KEY]})
    )
    route = respx.post(f"{BASE}/getai-agents/A/keys/k1/revoke").mock(
        return_value=httpx.Response(200, json=KEY | {"status": "revoked"})
    )

    assert [k.kid for k in client.keys.list("A")] == ["k1"]
    assert client.keys.revoke("A", "k1", reason="lost").status == "revoked"
    assert _body(route) == {"reason": "lost"}

    with pytest.raises(InvalidInputError):
        client.keys.revoke("A", "k1", reason="x" * 501)


#
# Client
#


def test_the_client_needs_a_key(monkeypatch):
    monkeypatch.delenv("GETAI_API_KEY", raising=False)

    with pytest.raises(Exception, match="GETAI_API_KEY"):
        GetaiClient()


def test_the_key_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("GETAI_API_KEY", "from-env")

    with respx.mock:
        route = respx.get(f"{BASE}/getai-agents/A").mock(
            return_value=httpx.Response(200, json=AGENT)
        )

        with GetaiClient(base_url=BASE) as client:
            client.agents.get("A")

    assert route.calls.last.request.headers["x-api-key"] == "from-env"


def test_the_repr_shows_the_url_and_no_key():
    text = repr(GetaiClient(api_key="sk-hidden", base_url=BASE))

    assert BASE in text and "sk-hidden" not in text


#
# Async
#


@respx.mock
async def test_the_async_client_covers_agents_and_keys():
    respx.post(f"{BASE}/getai-agents").mock(return_value=httpx.Response(201, json=AGENT))
    respx.get(f"{BASE}/getai-agents/A").mock(return_value=httpx.Response(200, json=AGENT))
    respx.post(f"{BASE}/getai-agents/A/suspend").mock(return_value=httpx.Response(200, json=AGENT))
    respx.post(f"{BASE}/getai-agents/A/resume").mock(return_value=httpx.Response(200, json=AGENT))
    respx.post(f"{BASE}/getai-agents/A/revoke").mock(return_value=httpx.Response(200, json=AGENT))
    respx.get(f"{BASE}/getai-agents").mock(
        return_value=httpx.Response(200, json={"items": [AGENT], "next_cursor": None})
    )
    respx.post(f"{BASE}/getai-agents/A/keys").mock(return_value=httpx.Response(201, json=KEY))
    respx.get(f"{BASE}/getai-agents/A/keys").mock(
        return_value=httpx.Response(200, json={"items": [KEY]})
    )
    respx.post(f"{BASE}/getai-agents/A/keys/k1/revoke").mock(
        return_value=httpx.Response(200, json=KEY)
    )

    async with AsyncGetaiClient(api_key="k", base_url=BASE) as client:
        assert (await client.agents.register("bot")).asid == "ASID-AGT-1"
        assert (await client.agents.get("A")).name == "bot"
        await client.agents.suspend("A", reason="r")
        await client.agents.resume("A")
        await client.agents.revoke("A")
        assert [a.asid async for a in client.agents.list()] == ["ASID-AGT-1"]
        assert (await client.keys.add("A", AgentKey.generate().public_jwk)).kid == "k1"
        assert [k.kid for k in await client.keys.list("A")] == ["k1"]
        assert (await client.keys.revoke("A", "k1")).kid == "k1"


@respx.mock
async def test_async_list_repeated_cursor_is_a_transport_error():
    respx.get(f"{BASE}/getai-agents").mock(
        return_value=httpx.Response(200, json={"items": [AGENT], "next_cursor": "same"})
    )

    async with AsyncGetaiClient(api_key="k", base_url=BASE) as client:
        with pytest.raises(TransportError):
            [a async for a in client.agents.list()]
