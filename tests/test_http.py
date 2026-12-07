"""The HTTP core: retries, backoff, idempotency, redirects and error mapping (httpx mocked)."""

import httpx
import pytest
import respx

from getai_sdk import (
    APIError,
    AuthenticationError,
    ConflictError,
    GetaiError,
    InvalidInputError,
    NotEntitledError,
    NotFoundError,
    OperatorSuspendedError,
    PermissionDeniedError,
    RateLimitError,
    TransportError,
    VocRequiredError,
)
from getai_sdk._models.operator import VocStatus
from getai_sdk.internal._http import (
    RETRY_AFTER_MAX,
    ApiKeyAuth,
    AsyncHttpClient,
    HttpClient,
)

BASE = "https://api.example/v1"
VOC = {"satisfied": True, "reason": None, "checked_at": None}


def _client(**kwargs):
    return HttpClient(auth=ApiKeyAuth("k"), base_url=BASE, **kwargs)


#
# Requests
#


@respx.mock
def test_the_key_and_user_agent_are_sent_and_the_model_is_parsed():
    route = respx.get(f"{BASE}/voc").mock(return_value=httpx.Response(200, json=VOC))

    result = _client().get("/voc", model=VocStatus)

    request = route.calls.last.request

    assert result.satisfied is True
    assert request.headers["x-api-key"] == "k"
    assert request.headers["user-agent"].startswith("getai-sdk/")


@respx.mock
def test_without_a_model_the_response_comes_back_whatever_its_status():
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(418, text="teapot"))

    assert _client(max_retries=0).get("/x").status_code == 418


@respx.mock
def test_a_redirect_is_never_followed():
    respx.get(f"{BASE}/x").mock(
        return_value=httpx.Response(302, headers={"location": "https://evil.example/"})
    )
    other = respx.get("https://evil.example/").mock(return_value=httpx.Response(200))

    assert _client().get("/x").status_code == 302
    assert not other.called


@pytest.mark.parametrize(
    "base",
    ["ftp://x", "http://api.example/v1", "api.example", "https://"],
)
def test_a_bad_base_url_is_refused(base):
    with pytest.raises(GetaiError):
        HttpClient(auth=None, base_url=base)


def test_plain_http_is_allowed_only_for_localhost():
    HttpClient(auth=None, base_url="http://localhost:8000")
    HttpClient(auth=None, base_url="http://127.0.0.1:8000")

    with pytest.raises(GetaiError):
        HttpClient(auth=None, base_url="http://example.com")


def test_a_negative_retry_count_and_an_empty_key_are_refused():
    with pytest.raises(GetaiError):
        HttpClient(auth=None, base_url=BASE, max_retries=-1)

    with pytest.raises(GetaiError):
        ApiKeyAuth("")


def test_the_key_is_not_in_the_repr():
    assert "k-secret" not in repr(ApiKeyAuth("k-secret"))


#
# Retries
#


@respx.mock
@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_a_get_is_retried_on_a_transient_status_then_succeeds(status, no_sleep):
    route = respx.get(f"{BASE}/voc").mock(
        side_effect=[httpx.Response(status), httpx.Response(200, json=VOC)]
    )

    assert _client().get("/voc", model=VocStatus).satisfied is True
    assert route.call_count == 2
    assert len(no_sleep) == 1


@respx.mock
def test_retries_stop_after_max_retries_and_the_last_error_is_raised(no_sleep):
    route = respx.get(f"{BASE}/voc").mock(return_value=httpx.Response(503, json={"error": "down"}))

    with pytest.raises(APIError) as err:
        _client(max_retries=2).get("/voc", model=VocStatus)

    assert err.value.status == 503
    assert route.call_count == 3


@respx.mock
def test_a_client_error_is_not_retried(no_sleep):
    route = respx.get(f"{BASE}/voc").mock(return_value=httpx.Response(404, json={}))

    with pytest.raises(NotFoundError):
        _client().get("/voc", model=VocStatus)

    assert route.call_count == 1 and no_sleep == []


@respx.mock
def test_a_post_without_an_idempotency_key_is_never_retried(no_sleep):
    route = respx.post(f"{BASE}/x").mock(return_value=httpx.Response(503))

    assert _client().post("/x", json={}).status_code == 503
    assert route.call_count == 1


@respx.mock
def test_a_post_with_an_idempotency_key_is_retried_with_the_same_key(no_sleep):
    route = respx.post(f"{BASE}/x").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={})]
    )

    assert _client().post("/x", json={}, idempotency_key=True).status_code == 200

    keys = {call.request.headers["idempotency-key"] for call in route.calls}

    assert route.call_count == 2 and len(keys) == 1


@respx.mock
def test_a_transport_error_is_retried_for_a_get_then_raised(no_sleep):
    route = respx.get(f"{BASE}/x").mock(side_effect=httpx.ConnectError("down"))

    with pytest.raises(TransportError):
        _client(max_retries=1).get("/x")

    assert route.call_count == 2


@respx.mock
def test_a_transport_error_is_not_retried_for_a_plain_post(no_sleep):
    route = respx.post(f"{BASE}/x").mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(TransportError):
        _client().post("/x", json={})

    assert route.call_count == 1


@respx.mock
def test_retry_after_seconds_is_used_and_capped(no_sleep):
    respx.get(f"{BASE}/a").mock(
        side_effect=[httpx.Response(429, headers={"retry-after": "3"}), httpx.Response(200)]
    )
    respx.get(f"{BASE}/b").mock(
        side_effect=[httpx.Response(429, headers={"retry-after": "9999"}), httpx.Response(200)]
    )

    _client().get("/a")
    _client().get("/b")

    assert no_sleep == [3.0, RETRY_AFTER_MAX]


@respx.mock
def test_without_retry_after_the_backoff_grows_and_stays_bounded(no_sleep):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(503))

    _client(max_retries=3).get("/x")

    assert len(no_sleep) == 3
    assert all(0 < delay <= 8.0 for delay in no_sleep)


@pytest.mark.parametrize(
    "raw, expected",
    [("5", 5.0), ("-3", 0.0), ("garbage", None), (None, None)],
)
def test_retry_after_parsing(raw, expected):
    headers = {} if raw is None else {"retry-after": raw}

    assert HttpClient._parse_retry_after(httpx.Response(429, headers=headers)) == expected


def test_retry_after_as_a_date_in_the_past_is_zero():
    response = httpx.Response(429, headers={"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"})

    assert HttpClient._parse_retry_after(response) == 0.0


#
# Errors
#


@respx.mock
@pytest.mark.parametrize(
    "status, body, cls",
    [
        (400, {}, InvalidInputError),
        (401, {}, AuthenticationError),
        (403, {}, PermissionDeniedError),
        (404, {}, NotFoundError),
        (409, {}, ConflictError),
        (422, {}, InvalidInputError),
        (500, {}, APIError),
        (403, {"code": "not_entitled"}, NotEntitledError),
        (403, {"code": "operator_suspended"}, OperatorSuspendedError),
        (409, {"code": "voc_required"}, VocRequiredError),
        (409, {"code": "key_limit"}, ConflictError),
        (400, {"code": "invalid_jwk"}, InvalidInputError),
        (404, {"code": "agent_not_found"}, NotFoundError),
    ],
)
def test_a_status_or_code_picks_the_error_class(status, body, cls):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(status, json=body))

    with pytest.raises(cls) as err:
        _client(max_retries=0).get("/x", model=VocStatus)

    assert type(err.value) is cls and err.value.status == status


@respx.mock
def test_the_error_carries_the_server_message_code_and_fields():
    respx.get(f"{BASE}/x").mock(
        return_value=httpx.Response(
            400, json={"error": "bad name", "code": "invalid_input", "field": "name"}
        )
    )

    with pytest.raises(InvalidInputError) as err:
        _client().get("/x", model=VocStatus)

    assert str(err.value) == "HTTP 400: bad name"
    assert err.value.code == "invalid_input" and err.value.field == "name"


@respx.mock
def test_voc_required_carries_its_reason_and_rate_limit_its_retry_after(no_sleep):
    respx.get(f"{BASE}/v").mock(
        return_value=httpx.Response(409, json={"code": "voc_required", "reason": "no_admin_user"})
    )
    respx.get(f"{BASE}/r").mock(
        return_value=httpx.Response(429, headers={"retry-after": "7"}, json={})
    )

    with pytest.raises(VocRequiredError) as voc:
        _client().get("/v", model=VocStatus)

    with pytest.raises(RateLimitError) as limited:
        _client(max_retries=0).get("/r", model=VocStatus)

    assert voc.value.reason == "no_admin_user"
    assert limited.value.retry_after == 7.0


@respx.mock
def test_a_non_json_error_body_is_clipped_into_the_message():
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(400, text="x" * 500))

    with pytest.raises(InvalidInputError) as err:
        _client().get("/x", model=VocStatus)

    assert str(err.value) == "HTTP 400: " + "x" * 200


@respx.mock
@pytest.mark.parametrize("body", [b"not json", b"[1]", b'{"satisfied": "no"}', b"{}"])
def test_a_success_body_that_does_not_fit_the_model_is_a_transport_error(body):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(200, content=body))

    with pytest.raises(TransportError):
        _client().get("/x", model=VocStatus)


#
# Async parity
#


@respx.mock
async def test_async_client_parses_retries_and_raises(no_sleep):
    route = respx.get(f"{BASE}/voc").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=VOC)]
    )

    async with AsyncHttpClient(auth=ApiKeyAuth("k"), base_url=BASE) as client:
        assert (await client.get("/voc", model=VocStatus)).satisfied is True

    assert route.call_count == 2 and len(no_sleep) == 1


@respx.mock
async def test_async_errors_and_idempotency(no_sleep):
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(404, json={}))
    post = respx.post(f"{BASE}/y").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=VOC)]
    )

    async with AsyncHttpClient(auth=ApiKeyAuth("k"), base_url=BASE) as client:
        with pytest.raises(NotFoundError):
            await client.get("/x", model=VocStatus)

        await client.post("/y", model=VocStatus, json={}, idempotency_key=True)

    assert len({c.request.headers["idempotency-key"] for c in post.calls}) == 1


@respx.mock
async def test_async_transport_error_is_raised_after_retries(no_sleep):
    route = respx.get(f"{BASE}/x").mock(side_effect=httpx.ConnectError("down"))

    async with AsyncHttpClient(auth=None, base_url=BASE, max_retries=1) as client:
        with pytest.raises(TransportError):
            await client.get("/x")

    assert route.call_count == 2
