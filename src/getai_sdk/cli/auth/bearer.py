"""Pluggable auth object that sends the CLI login token to the core http clients."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator

import httpx

from ..._errors import GetaiError
from .session import Session


class BearerTokenAuth(httpx.Auth):
    """Adds ``Authorization: Bearer <access token>``, refreshing the token when it is stale.

    Async only: every CLI command runs through ``run_async``. The token is fetched from the
    ``Session`` on each request, so a long command never sends an expired token.
    """

    def __init__(self, session: Session | None = None):
        self._session = session or Session()

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        credentials = await self._session.current()

        # Tokens go only to the host that issued them, and never follow a redirect.
        if request.url.host != httpx.URL(credentials.api_base_url).host:
            raise GetaiError("Refusing to send the login token to a different host")

        request.headers["Authorization"] = f"Bearer {credentials.access_token}"

        yield request

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        raise GetaiError("BearerTokenAuth supports async clients only")

        yield request  # pragma: no cover

    def __repr__(self) -> str:
        return f"{type(self).__name__}(token='***')"
