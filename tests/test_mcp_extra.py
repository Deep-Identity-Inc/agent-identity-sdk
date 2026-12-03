"""
Offline checks for the three ways the SDK is installed: without the ``mcp`` extra, with mcp 1.x
(which talks through httpx) and with mcp 2.x (httpx2). Each test runs only in the setup it is
about, so every CI matrix job exercises its own. Set ``GETAI_MCP_VARIANT`` (none, 1 or 2) to also
fail when the environment isn't the one the job meant to build.
"""

import asyncio
import importlib
import os
import socket
import threading
import time
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import pytest

from getai_sdk import AgentIdentity, AgentKey


def _installed_variant() -> str:
    try:
        return version("mcp").split(".")[0]
    except PackageNotFoundError:
        return "none"


VARIANT = _installed_variant()

only_without_mcp = pytest.mark.skipif(VARIANT != "none", reason="needs the mcp extra absent")
only_mcp_1 = pytest.mark.skipif(VARIANT != "1", reason="needs mcp 1.x")
only_mcp_2 = pytest.mark.skipif(VARIANT != "2", reason="needs mcp 2.x")


def _identity(base_url: str = "https://mcp.example.test") -> AgentIdentity:
    return AgentIdentity("ASID-AGT-TEST", AgentKey.generate(), base_url=base_url)


def test_environment_is_the_one_the_job_asked_for():
    expected = os.environ.get("GETAI_MCP_VARIANT")

    if expected is None:
        pytest.skip("GETAI_MCP_VARIANT is not set")

    assert expected == VARIANT


#
# Without the extra
#


@only_without_mcp
async def test_mcp_session_names_the_extra():
    with pytest.raises(ImportError, match=r"getai-sdk\[mcp\]"):
        async with _identity().mcp_session():
            pass


@only_without_mcp
def test_httpx2_auth_is_unavailable():
    with pytest.raises(ImportError, match="httpx2"):
        _identity().httpx_auth("httpx2")


@only_without_mcp
def test_importing_the_sdk_never_loads_mcp():
    import sys

    import getai_sdk  # noqa: F401

    assert "mcp" not in sys.modules


#
# With mcp, either version: one MCP server on localhost, reached through mcp_session()
#


def _serve(app: Any) -> tuple[int, Any]:
    import uvicorn

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()

    for _ in range(100):
        if server.started:
            break

        time.sleep(0.05)

    return port, server


def _with_token_route(app):
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    async def token(request):
        return JSONResponse({"access_token": "tok", "expires_in": 600, "token_type": "Bearer"})

    app.router.routes.insert(0, Route("/v1/agent-mcp/oauth/token", token, methods=["POST"]))

    return app


async def _call_ping_through_mcp_session(app) -> str:
    port, server = _serve(_with_token_route(app))

    try:
        identity = _identity(f"http://127.0.0.1:{port}")

        async with identity.mcp_session() as session:
            result = await asyncio.wait_for(session.call_tool("ping", {"x": "hi"}), timeout=10)

        return result.content[0].text
    finally:
        server.should_exit = True


@only_mcp_1
async def test_mcp_session_with_mcp_1():
    # Looked up by name: FastMCP exists in mcp 1.x only, and a type checker runs against one.
    FastMCP = importlib.import_module("mcp.server.fastmcp").FastMCP

    server = FastMCP(
        "test", streamable_http_path="/v1/agent-mcp", stateless_http=True, json_response=True
    )

    @server.tool()
    def ping(x: str) -> str:
        return f"pong {x}"

    assert await _call_ping_through_mcp_session(server.streamable_http_app()) == "pong hi"


@only_mcp_2
async def test_mcp_session_with_mcp_2():
    # Looked up by name: MCPServer exists in mcp 2.x only.
    MCPServer = importlib.import_module("mcp.server").MCPServer

    server = MCPServer("test")

    @server.tool()
    def ping(x: str) -> str:
        return f"pong {x}"

    app = server.streamable_http_app(
        streamable_http_path="/v1/agent-mcp", stateless_http=True, json_response=True
    )

    assert await _call_ping_through_mcp_session(app) == "pong hi"


@only_mcp_2
def test_httpx2_auth_is_an_httpx2_auth():
    import httpx2

    assert isinstance(_identity().httpx_auth("httpx2"), httpx2.Auth)


@only_mcp_1
def test_httpx_auth_is_an_httpx_auth():
    import httpx

    assert isinstance(_identity().httpx_auth("httpx"), httpx.Auth)


@only_mcp_2
def test_httpx2_attestation_auth_signs_a_request():
    import httpx2

    from getai_sdk.internal._agent_auth import ATTESTATION_HEADER

    seen: list[Any] = []

    def handler(request: Any) -> Any:
        seen.append(request)

        return httpx2.Response(200)

    identity = _identity()

    with httpx2.Client(
        transport=httpx2.MockTransport(handler), auth=identity.attestation_auth("httpx2")
    ) as http:
        http.post("https://tool.example/api", content=b"{}")

    assert ATTESTATION_HEADER in seen[0].headers
    assert "authorization" not in seen[0].headers


@only_without_mcp
def test_httpx2_attestation_auth_is_unavailable():
    with pytest.raises(ImportError, match="httpx2"):
        _identity().attestation_auth("httpx2")
