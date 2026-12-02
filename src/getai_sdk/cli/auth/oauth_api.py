"""
The three OAuth calls the CLI makes to open-api: authorization code exchange, refresh and revoke.

The OAuth endpoints are served by the MCP gateway, not the API-key API, so every call goes to
the separately configured ``oauth_url``. These calls deliberately do
not use ``AsyncHttpClient``: its retry policy must never replay a one-time refresh token.

Errors carry the server's ``error_description`` only. No token, code or verifier is ever put
into a message.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from ..._errors import APIError, AuthenticationError, GetaiError, TransportError

CLIENT_ID = "getai-cli"

TOKEN_PATH = "/oauth/token"
AUTHORIZE_PATH = "/oauth/authorize"
REVOKE_PATH = "/oauth/revoke"

INVALID_GRANT = "invalid_grant"

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class TokenResponse:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_in: int


def normalize_oauth_url(oauth_url: str) -> str:
    """Validate the OAuth server url and drop a trailing slash.

    OAuth is served by the MCP gateway (``mcp.deepidv.com``), a different host from the
    API-key API, so it is configured on its own and never derived from the API base url.
    A stage prefix (``https://host/dev``) is kept as given.
    """
    parsed = urlparse(oauth_url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise GetaiError(f"Invalid oauth_url: {oauth_url!r}")

    # Tokens must never travel over plain http to a remote host.
    if parsed.scheme != "https" and parsed.hostname not in _LOCAL_HOSTS:
        raise GetaiError("oauth_url must use https unless it points at localhost")

    return oauth_url.rstrip("/")


async def exchange_code(
    client: httpx.AsyncClient,
    oauth_url: str,
    *,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> TokenResponse:
    return await _post_token(
        client,
        oauth_url,
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
    )


async def refresh(
    client: httpx.AsyncClient, oauth_url: str, *, refresh_token: str
) -> TokenResponse:
    return await _post_token(
        client,
        oauth_url,
        {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": CLIENT_ID},
    )


async def revoke(client: httpx.AsyncClient, oauth_url: str, *, refresh_token: str) -> None:
    """End the session server-side. Raises on any failure; the caller decides if it matters."""
    response = await _post(
        client, oauth_url, REVOKE_PATH, {"token": refresh_token, "client_id": CLIENT_ID}
    )

    if not response.is_success:
        raise _error(response)


async def _post_token(
    client: httpx.AsyncClient, oauth_url: str, form: dict[str, str]
) -> TokenResponse:
    response = await _post(client, oauth_url, TOKEN_PATH, form)

    if not response.is_success:
        raise _error(response)

    try:
        body = response.json()

        return TokenResponse(
            access_token=_str(body, "access_token"),
            refresh_token=_str(body, "refresh_token"),
            expires_in=int(body["expires_in"]),
        )
    except (ValueError, KeyError, TypeError) as err:
        raise TransportError("The token response was not in the expected shape") from err


def _str(body: dict[str, Any], key: str) -> str:
    value = body[key]

    if not isinstance(value, str) or not value:
        raise TypeError(key)

    return value


async def _post(
    client: httpx.AsyncClient, oauth_url: str, path: str, form: dict[str, str]
) -> httpx.Response:
    url = normalize_oauth_url(oauth_url) + path

    try:
        return await client.post(url, data=form, headers={"Accept": "application/json"})
    except httpx.TransportError as err:
        raise TransportError(f"POST {url} failed: {type(err).__name__}") from err


def _error(response: httpx.Response) -> APIError:
    code: str | None = None
    message = response.reason_phrase

    try:
        body = response.json()
    except ValueError:
        body = None

    if isinstance(body, dict):
        if isinstance(body.get("error"), str):
            code = body["error"]

        if isinstance(body.get("error_description"), str):
            message = body["error_description"]

    # invalid_grant and invalid_client both mean "this login can't continue".
    cls = AuthenticationError if code in (INVALID_GRANT, "invalid_client") else APIError

    return cls(message, status=response.status_code, code=code)
