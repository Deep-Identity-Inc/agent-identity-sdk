"""Pluggable auth object that sends the CLI login token to the core http clients."""

from __future__ import annotations

from collections.abc import Generator

import httpx


class BearerTokenAuth(httpx.Auth):
    def __init__(self, token: str):
        raise NotImplementedError

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        raise NotImplementedError
        yield request  # pragma: no cover
