"""``AgentIdentity``: how an AI agent in production authenticates with only its own key."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import weakref
from collections.abc import AsyncGenerator, Generator
from dataclasses import dataclass
from typing import Any

import httpx

from ._agent_key import AgentKey
from ._errors import (
    APIError,
    AuthenticationError,
    GetaiError,
    InvalidInputError,
    RateLimitError,
    TransportError,
)
from .internal._agent_auth import CLIENT_ASSERTION_TYPE, SCOPE, client_assertion, dpop_proof
from .internal._http import DEFAULT_MCP_BASE_URL, DEFAULT_TIMEOUT, _HttpCore

AGENT_MCP_PATH = "/v1/agent-mcp"

# A token is replaced once this share of its lifetime has passed, so a request never
# leaves with a token about to expire.
REFRESH_AT_FRACTION = 0.8


@dataclass(frozen=True)
class _AccessToken:
    value: str
    refresh_at: float  # time.monotonic()
    bound: bool  # DPoP-bound: sent with the DPoP scheme and a proof per request

    def is_fresh(self) -> bool:
        return time.monotonic() < self.refresh_at


class AgentIdentity:
    """
    An AI agent's runtime credentials: its ASID and private key, no API key.

    Gets access tokens with the OAuth client credentials grant (``private_key_jwt``), adds DPoP
    proofs when ``dpop`` is on (required when the AI agent has ``require_dpop``), and renews the
    token before it expires. ``base_url`` is the MCP gateway origin; ``resource_url`` overrides
    the endpoint URL when the server's canonical URL differs from ``{base_url}/v1/agent-mcp``.
    """

    def __init__(
        self,
        asid: str,
        key: AgentKey,
        *,
        dpop: bool = True,
        base_url: str | None = None,
        resource_url: str | None = None,
        timeout: float | None = None,
    ):
        if not asid:
            raise InvalidInputError("asid must be a non-empty string", field="asid")

        if not isinstance(key, AgentKey):
            raise InvalidInputError("key must be an AgentKey", field="key")

        self._asid = asid
        self._key = key
        self._dpop = dpop
        self._timeout = DEFAULT_TIMEOUT if timeout is None else timeout

        origin = (base_url or DEFAULT_MCP_BASE_URL).rstrip("/")

        self._resource_url = (resource_url or f"{origin}{AGENT_MCP_PATH}").rstrip("/")
        self._issuer = f"{self._resource_url}/oauth"
        self._token_url = f"{self._issuer}/token"

        self._token: _AccessToken | None = None
        self._thread_lock = threading.Lock()
        self._async_locks: weakref.WeakKeyDictionary[Any, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )

    @property
    def asid(self) -> str:
        return self._asid

    @property
    def resource_url(self) -> str:
        """The MCP endpoint: the token audience and the DPoP ``htu`` of every request."""
        return self._resource_url

    #
    # Tokens
    #

    def token(self) -> str:
        """A current access token, fetched or renewed when needed (sync)."""
        with self._thread_lock:
            cached = self._token

            if cached is not None and cached.is_fresh():
                return cached.value

            with httpx.Client(timeout=self._timeout) as http:
                try:
                    response = http.send(self._token_request())
                except httpx.HTTPError as err:
                    raise _transport_error(err) from None

            return self._accept(response).value

    async def atoken(self) -> str:
        """A current access token, fetched or renewed when needed (async)."""
        async with self._async_lock():
            cached = self._token

            if cached is not None and cached.is_fresh():
                return cached.value

            async with httpx.AsyncClient(timeout=self._timeout) as http:
                try:
                    response = await http.send(self._token_request())
                except httpx.HTTPError as err:
                    raise _transport_error(err) from None

            return self._accept(response).value

    def _token_request(self) -> httpx.Request:
        headers: dict[str, str] = {}

        if self._dpop:
            headers["DPoP"] = dpop_proof(self._key, "POST", self._token_url)

        return httpx.Request(
            "POST",
            self._token_url,
            headers=headers,
            data={
                "grant_type": "client_credentials",
                "client_assertion_type": CLIENT_ASSERTION_TYPE,
                "client_assertion": client_assertion(self._key, self._asid, self._issuer),
                "scope": SCOPE,
                "resource": self._resource_url,
            },
        )

    def _accept(self, response: httpx.Response) -> _AccessToken:
        if response.status_code != 200:
            raise _token_error(response)

        try:
            body = response.json()
            value = body["access_token"]
            expires_in = float(body["expires_in"])
        except (ValueError, KeyError, TypeError):
            raise TransportError("The token endpoint returned an unexpected response") from None

        if not isinstance(value, str) or not value or expires_in <= 0:
            raise TransportError("The token endpoint returned an unexpected response")

        # The server says "Bearer" even for a DPoP-bound token: what we asked for decides.
        token = _AccessToken(
            value=value,
            refresh_at=time.monotonic() + expires_in * REFRESH_AT_FRACTION,
            bound=self._dpop,
        )

        self._token = token

        return token

    def _async_lock(self) -> asyncio.Lock:
        # An asyncio.Lock belongs to one event loop; keep one per running loop.
        loop = asyncio.get_running_loop()

        if loop not in self._async_locks:
            self._async_locks[loop] = asyncio.Lock()

        return self._async_locks[loop]

    #
    # Authenticating requests
    #

    def httpx_auth(self) -> httpx.Auth:
        """An ``httpx.Auth`` for sync and async clients that call the MCP endpoint."""
        return _AgentAuth(self)

    def _authorize(self, request: httpx.Request, token: _AccessToken) -> None:
        # The token and the proof go to the AI agent endpoint only.
        target = httpx.URL(self._resource_url)

        if (request.url.scheme, request.url.host, request.url.port) != (
            target.scheme,
            target.host,
            target.port,
        ):
            raise GetaiError("Refusing to send the AI agent's token to a different host")

        if token.bound:
            request.headers["Authorization"] = f"DPoP {token.value}"
            request.headers["DPoP"] = dpop_proof(
                self._key, request.method, self._resource_url, access_token=token.value
            )
        else:
            request.headers["Authorization"] = f"Bearer {token.value}"
            request.headers.pop("DPoP", None)

    def __repr__(self) -> str:
        return f"AgentIdentity(asid={self._asid!r}, dpop={self._dpop})"


class _AgentAuth(httpx.Auth):
    """
    Fetches the token through the caller's own httpx client (so its transport, proxy and
    timeout apply), signs every request, and retries once with a new token after a 401.
    """

    def __init__(self, identity: AgentIdentity):
        self._identity = identity

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        identity = self._identity

        for attempt in range(2):
            with identity._thread_lock:
                token = identity._token

                if token is None or not token.is_fresh():
                    response = yield identity._token_request()

                    response.read()

                    token = identity._accept(response)

            identity._authorize(request, token)

            response = yield request

            if response.status_code != 401 or attempt == 1:
                return

            identity._token = None

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        identity = self._identity

        for attempt in range(2):
            async with identity._async_lock():
                token = identity._token

                if token is None or not token.is_fresh():
                    response = yield identity._token_request()

                    await response.aread()

                    token = identity._accept(response)

            identity._authorize(request, token)

            response = yield request

            if response.status_code != 401 or attempt == 1:
                return

            identity._token = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(asid={self._identity.asid!r})"


def _transport_error(err: httpx.HTTPError) -> TransportError:
    # httpx messages can carry the URL but never the request body.
    return TransportError(f"Could not reach the token endpoint: {type(err).__name__}")


def _token_error(response: httpx.Response) -> APIError:
    """An OAuth error body (RFC 6749 §5.2) as an SDK error. Nothing request-side is echoed."""
    status = response.status_code

    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = None

    code = body.get("error") if isinstance(body, dict) else None
    description = body.get("error_description") if isinstance(body, dict) else None
    message = (
        f"{code}: {description}" if code and description else (code or "token request refused")
    )

    if description == "dpop_required":
        message = "This AI agent requires DPoP. Create the AgentIdentity with dpop=True."

    if status == 429:
        return RateLimitError(
            message,
            status=status,
            code=code,
            body=body,
            retry_after=_HttpCore._parse_retry_after(response),
        )

    if status >= 500:
        return APIError(message, status=status, code=code, body=body)

    return AuthenticationError(message, status=status, code=code, body=body)
