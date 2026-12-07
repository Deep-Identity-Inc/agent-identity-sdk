"""``AgentIdentity.mcp_session()``. The only module that imports ``mcp``, and only when called."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ._identity import AgentIdentity

# The MCP SDK's own defaults for a streamable HTTP client.
_CONNECT_TIMEOUT = 30.0
_READ_TIMEOUT = 300.0


@asynccontextmanager
async def mcp_session(identity: AgentIdentity, url: str | None = None) -> AsyncIterator[Any]:
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except ModuleNotFoundError as err:
        # Only a missing mcp package means the extra is missing; any other failed import is
        # a different problem and keeps its own message.
        if err.name is None or err.name.split(".")[0] != "mcp":
            raise

        raise ImportError(
            'mcp_session() needs the "mcp" extra: pip install "getai-sdk[mcp]"'
        ) from None

    async with AsyncExitStack() as stack:
        http = await stack.enter_async_context(_http_client(identity))

        # 1.x yields (read, write, get_session_id) and 2.x (read, write): take the first two.
        streams = await stack.enter_async_context(
            streamable_http_client(url or identity.resource_url, http_client=http)
        )
        session = await stack.enter_async_context(ClientSession(streams[0], streams[1]))

        await session.initialize()

        yield session


def _http_client(identity: AgentIdentity) -> Any:
    """
    An ``AsyncClient`` of the HTTP library the installed ``mcp`` talks through, carrying the
    AI agent's auth. mcp 1.x uses httpx and mcp 2.x httpx2: the client handed to it must match.
    Returned as ``Any`` because the two libraries' types are deliberately not interchangeable.
    """
    if _mcp_major_version() >= 2:
        import httpx2

        return httpx2.AsyncClient(
            auth=identity.httpx_auth("httpx2"),
            timeout=httpx2.Timeout(_CONNECT_TIMEOUT, read=_READ_TIMEOUT),
        )

    import httpx

    return httpx.AsyncClient(
        auth=identity.httpx_auth("httpx"),
        timeout=httpx.Timeout(_CONNECT_TIMEOUT, read=_READ_TIMEOUT),
    )


def _mcp_major_version() -> int:
    try:
        return int(version("mcp").split(".")[0])
    except (PackageNotFoundError, ValueError):
        return 1
