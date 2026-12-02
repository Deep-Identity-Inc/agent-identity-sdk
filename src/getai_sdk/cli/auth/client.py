"""The authenticated client the CLI commands use, built from the stored login."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ..._client import AsyncGetaiClient
from .bearer import BearerTokenAuth
from .session import Session


@asynccontextmanager
async def authenticated_client() -> AsyncIterator[AsyncGetaiClient]:
    """An ``AsyncGetaiClient`` that sends the login token to the server that issued it.

    The login token is served through the MCP gateway (the ``oauth_url`` the person logged in
    at), not the API-key gateway, so the client's base url is that origin plus ``/v1``. Raises
    ``AuthenticationError`` when nobody is logged in or the session has ended.
    """
    session = Session()
    credentials = await session.current()

    client = AsyncGetaiClient._from_auth(
        BearerTokenAuth(session), base_url=f"{credentials.oauth_url}/v1"
    )

    try:
        yield client
    finally:
        await client.aclose()
