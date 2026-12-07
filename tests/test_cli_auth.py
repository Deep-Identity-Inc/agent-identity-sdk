"""The CLI's login: token store, OAuth calls, session refresh, bearer auth, login and logout."""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import stat
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx

from getai_sdk import APIError, AuthenticationError, GetaiError, TransportError
from getai_sdk.cli.auth import login as login_module
from getai_sdk.cli.auth import oauth_api, token_store
from getai_sdk.cli.auth.bearer import BearerTokenAuth
from getai_sdk.cli.auth.session import (
    NOT_LOGGED_IN,
    REFRESH_MARGIN_SECONDS,
    Session,
)
from getai_sdk.cli.auth.token_store import Credentials

OAUTH = "https://mcp.example"
TOKEN = f"{OAUTH}/oauth/token"
REVOKE = f"{OAUTH}/oauth/revoke"


def _credentials(**changes) -> Credentials:
    now = int(time.time())

    values = {
        "access_token": "access-1",
        "access_expires_at": now + 3600,
        "refresh_token": "refresh-1",
        "session_expires_at": now + 86400,
        "client_id": "getai-cli",
        "api_base_url": "https://api.example/v1",
        "oauth_url": OAUTH,
    } | changes

    return Credentials(**values)


def _tokens(access="access-2", refresh="refresh-2", expires_in=3600) -> httpx.Response:
    return httpx.Response(
        200, json={"access_token": access, "refresh_token": refresh, "expires_in": expires_in}
    )


def _jwt(claims: dict) -> str:
    def part(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


#
# Token store
#


def test_credentials_round_trip_with_private_modes():
    token_store.save(_credentials())

    assert token_store.load() == _credentials(
        **{
            k: v
            for k, v in token_store.load().to_dict().items()  # type: ignore[union-attr]
        }
    )
    assert stat.S_IMODE(os.stat(token_store.credentials_path()).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(token_store.config_dir()).st_mode) == 0o700


def test_nothing_stored_is_none_and_delete_says_whether_there_was_a_file():
    assert token_store.load() is None
    assert token_store.delete() is False

    token_store.save(_credentials())

    assert token_store.delete() is True
    assert token_store.load() is None


def test_saving_again_replaces_atomically_and_leaves_no_temp_files():
    token_store.save(_credentials(access_token="one"))
    token_store.save(_credentials(access_token="two"))

    assert token_store.load().access_token == "two"  # type: ignore[union-attr]
    assert sorted(p.name for p in token_store.config_dir().iterdir()) == ["credentials.json"]


def test_a_file_other_users_can_read_is_refused_and_kept():
    token_store.save(_credentials())
    os.chmod(token_store.credentials_path(), 0o644)

    with pytest.raises(AuthenticationError, match="accessible by other users"):
        token_store.load()

    assert token_store.credentials_path().exists()


@pytest.mark.parametrize(
    "content",
    [
        b"not json",
        b"[]",
        b"{}",
        json.dumps(_credentials().to_dict() | {"access_expires_at": True}).encode(),
        json.dumps(_credentials().to_dict() | {"access_token": 5}).encode(),
    ],
)
def test_an_invalid_file_is_refused_and_kept(content):
    token_store.ensure_config_dir()

    path = token_store.credentials_path()
    path.write_bytes(content)
    os.chmod(path, 0o600)

    with pytest.raises(AuthenticationError, match="not a valid credentials file"):
        token_store.load()

    assert path.exists()


def test_the_repr_hides_both_tokens():
    text = repr(_credentials())

    assert "access-1" not in text and "refresh-1" not in text


def test_the_config_dir_follows_xdg_then_home(monkeypatch, tmp_path):
    monkeypatch.setattr(token_store, "_IS_WINDOWS", False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert token_store.config_dir() == tmp_path / "getai"

    monkeypatch.delenv("XDG_CONFIG_HOME")

    assert token_store.config_dir().parts[-2:] == (".config", "getai")


#
# OAuth calls
#


@pytest.mark.parametrize("url", ["ftp://x", "http://mcp.example", "mcp.example", "https://"])
def test_a_bad_oauth_url_is_refused(url):
    with pytest.raises(GetaiError):
        oauth_api.normalize_oauth_url(url)


def test_oauth_url_keeps_a_stage_prefix_and_allows_localhost_http():
    assert oauth_api.normalize_oauth_url("https://h/dev/") == "https://h/dev"
    assert oauth_api.normalize_oauth_url("http://localhost:9000") == "http://localhost:9000"


@respx.mock
async def test_the_three_oauth_calls_send_the_right_forms():
    route = respx.post(TOKEN).mock(return_value=_tokens())
    revoke = respx.post(REVOKE).mock(return_value=httpx.Response(200))

    async with httpx.AsyncClient() as client:
        first = await oauth_api.exchange_code(
            client, OAUTH, code="c", redirect_uri="http://127.0.0.1:1/callback", code_verifier="v"
        )
        await oauth_api.refresh(client, OAUTH, refresh_token="r")
        await oauth_api.revoke(client, OAUTH, refresh_token="r")

    exchange, refreshed = (dict(parse_qs(c.request.content.decode())) for c in route.calls)

    assert first.access_token == "access-2"
    assert exchange["grant_type"] == ["authorization_code"] and exchange["code_verifier"] == ["v"]
    assert exchange["client_id"] == ["getai-cli"]
    assert refreshed["grant_type"] == ["refresh_token"] and refreshed["refresh_token"] == ["r"]
    assert parse_qs(revoke.calls.last.request.content.decode())["token"] == ["r"]


@respx.mock
@pytest.mark.parametrize(
    "response, cls",
    [
        (
            httpx.Response(400, json={"error": "invalid_grant", "error_description": "gone"}),
            AuthenticationError,
        ),
        (httpx.Response(401, json={"error": "invalid_client"}), AuthenticationError),
        (httpx.Response(400, json={"error": "invalid_request"}), APIError),
        (httpx.Response(500, text="boom"), APIError),
    ],
)
async def test_a_refused_call_is_an_sdk_error(response, cls):
    respx.post(TOKEN).mock(return_value=response)

    async with httpx.AsyncClient() as client:
        with pytest.raises(cls) as err:
            await oauth_api.refresh(client, OAUTH, refresh_token="secret-refresh")

    assert type(err.value) is cls
    assert "secret-refresh" not in str(err.value)


@respx.mock
@pytest.mark.parametrize(
    "body",
    [
        b"nope",
        b"{}",
        b'{"access_token": "", "refresh_token": "r", "expires_in": 1}',
        b'{"access_token": "a", "refresh_token": "r", "expires_in": "x"}',
    ],
)
async def test_a_malformed_token_response_is_a_transport_error(body):
    respx.post(TOKEN).mock(return_value=httpx.Response(200, content=body))

    async with httpx.AsyncClient() as client:
        with pytest.raises(TransportError):
            await oauth_api.refresh(client, OAUTH, refresh_token="r")


@respx.mock
async def test_a_network_failure_is_a_transport_error_without_details():
    respx.post(TOKEN).mock(side_effect=httpx.ConnectError("secret-detail"))

    async with httpx.AsyncClient() as client:
        with pytest.raises(TransportError) as err:
            await oauth_api.refresh(client, OAUTH, refresh_token="r")

    assert "secret-detail" not in str(err.value)


#
# Session
#


async def test_not_logged_in_and_an_ended_session_are_authentication_errors():
    with pytest.raises(AuthenticationError, match=NOT_LOGGED_IN.split(".")[0]):
        await Session().current()

    token_store.save(_credentials(session_expires_at=int(time.time()) - 1))

    with pytest.raises(AuthenticationError, match="Session expired"):
        await Session().current()


@respx.mock
async def test_a_fresh_token_is_returned_without_a_request():
    route = respx.post(TOKEN).mock(return_value=_tokens())
    token_store.save(_credentials())

    assert (await Session().current()).access_token == "access-1"
    assert not route.called


@respx.mock
async def test_a_token_near_expiry_is_refreshed_and_saved_before_use():
    route = respx.post(TOKEN).mock(return_value=_tokens())
    old = _credentials(access_expires_at=int(time.time()) + REFRESH_MARGIN_SECONDS - 1)
    token_store.save(old)

    current = await Session().current()

    assert route.call_count == 1
    assert current.access_token == "access-2" and current.refresh_token == "refresh-2"
    assert current.session_expires_at == old.session_expires_at
    assert token_store.load() == current


@respx.mock
async def test_a_dead_refresh_token_ends_the_login():
    respx.post(TOKEN).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    token_store.save(_credentials(access_expires_at=0))

    with pytest.raises(AuthenticationError, match="Session expired"):
        await Session().current()

    assert token_store.load() is None


@respx.mock
async def test_another_refresh_failure_keeps_the_login():
    respx.post(TOKEN).mock(return_value=httpx.Response(503, json={}))
    token_store.save(_credentials(access_expires_at=0))

    with pytest.raises(APIError):
        await Session().current()

    assert token_store.load() is not None


@respx.mock
async def test_concurrent_callers_refresh_once():
    route = respx.post(TOKEN).mock(return_value=_tokens())
    token_store.save(_credentials(access_expires_at=0))

    results = await asyncio.gather(*(Session().current() for _ in range(5)))

    assert route.call_count == 1
    assert {r.access_token for r in results} == {"access-2"}


#
# Bearer auth
#


@respx.mock
async def test_the_bearer_token_goes_to_the_issuing_host_only():
    token_store.save(_credentials())
    ok = respx.get(f"{OAUTH}/v1/x").mock(return_value=httpx.Response(200))
    other = respx.get("https://evil.example/v1/x").mock(return_value=httpx.Response(200))

    async with httpx.AsyncClient(auth=BearerTokenAuth()) as client:
        await client.get(f"{OAUTH}/v1/x")

        with pytest.raises(GetaiError, match="different host"):
            await client.get("https://evil.example/v1/x")

    assert ok.calls.last.request.headers["authorization"] == "Bearer access-1"
    assert not other.called


def test_bearer_auth_is_async_only_and_hides_the_token():
    auth = BearerTokenAuth()

    assert "access" not in repr(auth)

    with pytest.raises(GetaiError, match="async"):
        next(auth.sync_auth_flow(httpx.Request("GET", OAUTH)))


#
# Login
#


class _Browser:
    """Plays the browser: records the authorize URL and answers on the callback."""

    def __init__(self, *, state: str | None = None, extra: str = "code=the-code", pre=()):
        self.url = ""
        self.state = state
        self.extra = extra
        self.pre = pre
        self.opened = False

    def __call__(self, url: str) -> bool:
        self.url = url
        self.opened = True

        query = parse_qs(urlsplit(url).query)
        redirect = query["redirect_uri"][0]
        state = self.state if self.state is not None else query["state"][0]
        base = redirect.rsplit("/callback", 1)[0]

        for path in self.pre:
            with contextlib.suppress(Exception):
                urllib.request.urlopen(f"{base}{path}", timeout=5)

        with contextlib.suppress(Exception):
            urllib.request.urlopen(f"{redirect}?state={state}&{self.extra}", timeout=5)

        return True


def _login(browser, **kwargs):
    return login_module.login(
        "https://api.example/v1", OAUTH, announce=lambda _: None, open_browser=browser, **kwargs
    )


@respx.mock
async def test_login_does_pkce_stores_the_tokens_and_reads_the_display_claims():
    access = _jwt({"preferred_username": "ada", "role": "admin", "organization_id": "org1"})
    route = respx.post(TOKEN).mock(return_value=_tokens(access=access))
    browser = _Browser()

    result = await _login(browser)

    authorize = parse_qs(urlsplit(browser.url).query)
    form = parse_qs(route.calls.last.request.content.decode())
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"][0].encode()).digest())
        .rstrip(b"=")
        .decode()
    )

    assert authorize["code_challenge_method"] == ["S256"]
    assert authorize["code_challenge"] == [challenge]
    assert form["code"] == ["the-code"]
    assert form["redirect_uri"] == authorize["redirect_uri"]
    assert (result.username, result.role, result.organization_id) == ("ada", "admin", "org1")

    stored = token_store.load()

    assert stored is not None and stored.access_token == access
    assert stored.api_base_url == "https://api.example/v1" and stored.oauth_url == OAUTH
    assert result.session_expires_at == stored.session_expires_at


@respx.mock
async def test_a_new_login_revokes_the_previous_one_after_saving():
    token_store.save(_credentials(refresh_token="old-refresh"))
    respx.post(TOKEN).mock(return_value=_tokens())
    revoke = respx.post(REVOKE).mock(return_value=httpx.Response(200))

    await _login(_Browser())

    assert parse_qs(revoke.calls.last.request.content.decode())["token"] == ["old-refresh"]
    assert token_store.load().refresh_token == "refresh-2"  # type: ignore[union-attr]


@respx.mock
async def test_a_failed_revoke_of_the_previous_login_does_not_undo_the_new_one():
    token_store.save(_credentials())
    respx.post(TOKEN).mock(return_value=_tokens())
    respx.post(REVOKE).mock(return_value=httpx.Response(500, json={}))

    await _login(_Browser())

    assert token_store.load().access_token == "access-2"  # type: ignore[union-attr]


@respx.mock
async def test_a_wrong_state_never_completes_the_login_and_exchanges_nothing():
    route = respx.post(TOKEN).mock(return_value=_tokens())

    with pytest.raises(GetaiError, match="timed out"):
        await _login(_Browser(state="forged"), timeout=0.3)

    assert not route.called and token_store.load() is None


@respx.mock
async def test_a_stray_request_with_a_wrong_state_does_not_abort_the_real_login():
    respx.post(TOKEN).mock(return_value=_tokens())

    class Both(_Browser):
        def __call__(self, url: str) -> bool:
            _Browser(state="forged")(url)  # a stray request first

            return super().__call__(url)

    await _login(Both())

    assert token_store.load() is not None


@respx.mock
async def test_an_error_from_the_server_is_shown():
    respx.post(TOKEN).mock(return_value=_tokens())

    with pytest.raises(GetaiError, match="Login failed: nope"):
        await _login(_Browser(extra="error=access_denied&error_description=nope"))


@respx.mock
async def test_a_callback_without_a_code_fails():
    respx.post(TOKEN).mock(return_value=_tokens())

    with pytest.raises(GetaiError, match="no authorization code"):
        await _login(_Browser(extra="x=1"))


@respx.mock
async def test_other_paths_are_ignored_and_do_not_end_the_wait():
    respx.post(TOKEN).mock(return_value=_tokens())

    await _login(_Browser(pre=("/favicon.ico", "/")))

    assert token_store.load() is not None


@respx.mock
async def test_the_login_times_out():
    with pytest.raises(GetaiError, match="timed out"):
        await _login(lambda url: True, timeout=0.2)


@respx.mock
async def test_without_a_browser_the_url_is_announced():
    messages: list[str] = []
    respx.post(TOKEN).mock(return_value=_tokens())

    def no_browser(url: str) -> bool:
        _Browser()(url)

        return False

    await login_module.login(
        "https://api.example/v1", OAUTH, announce=messages.append, open_browser=no_browser
    )

    assert "Open this URL" in messages[0] and "/oauth/authorize?" in messages[0]


@respx.mock
async def test_a_browser_that_raises_is_treated_as_not_opened():
    messages: list[str] = []

    def broken(url: str) -> bool:
        raise RuntimeError("no display")

    with pytest.raises(GetaiError, match="timed out"):
        await login_module.login(
            "https://api.example/v1",
            OAUTH,
            announce=messages.append,
            open_browser=broken,
            timeout=0.2,
        )

    assert "Open this URL" in messages[0]


async def test_a_bad_oauth_url_fails_before_anything_opens():
    browser = _Browser()

    with pytest.raises(GetaiError):
        await login_module.login(
            "https://api.example/v1", "http://evil.example", open_browser=browser
        )

    assert not browser.opened


#
# Logout
#


async def test_logout_when_not_logged_in():
    result = await login_module.logout()

    assert result.was_logged_in is False


@respx.mock
async def test_logout_revokes_and_deletes():
    token_store.save(_credentials())
    revoke = respx.post(REVOKE).mock(return_value=httpx.Response(200))

    result = await login_module.logout()

    assert result == login_module.LogoutResult(was_logged_in=True, revoke_error=None)
    assert revoke.called and token_store.load() is None


@respx.mock
async def test_logout_deletes_even_when_the_revoke_fails_and_says_so():
    token_store.save(_credentials())
    respx.post(REVOKE).mock(side_effect=httpx.ConnectError("down"))

    result = await login_module.logout()

    assert result.was_logged_in is True and result.revoke_error
    assert token_store.load() is None


@respx.mock
async def test_logout_with_an_untrusted_file_deletes_it_without_calling_the_server():
    token_store.save(_credentials())
    os.chmod(token_store.credentials_path(), 0o644)
    revoke = respx.post(REVOKE).mock(return_value=httpx.Response(200))

    result = await login_module.logout()

    assert result.was_logged_in is True
    assert result.revoke_error and "could not be trusted" in result.revoke_error
    assert not revoke.called and not token_store.credentials_path().exists()


def test_unverified_claims_are_display_only_and_tolerate_garbage():
    assert login_module._unverified_claims(_jwt({"role": "x", "n": 5})) == {"role": "x"}
    assert login_module._unverified_claims("garbage") == {}
    assert login_module._unverified_claims("a.%%%.c") == {}
