"""``client.agents``: thin wrappers that run operations from ``internal.ops.agents``."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

from .._models import Agent
from ..internal._http import AsyncHttpClient, HttpClient


class Agents:
    def __init__(self, http: HttpClient):
        self._http = http

    def register(
        self,
        name: str,
        *,
        description: str | None = None,
        self_asserted: dict[str, str] | None = None,
    ) -> Agent:
        raise NotImplementedError

    def get(self, asid: str) -> Agent:
        raise NotImplementedError

    def list(self, *, limit: int | None = None) -> Iterator[Agent]:
        raise NotImplementedError

    def suspend(self, asid: str, *, reason: str | None = None) -> Agent:
        raise NotImplementedError

    def resume(self, asid: str) -> Agent:
        raise NotImplementedError

    def revoke(self, asid: str, *, reason: str | None = None) -> Agent:
        raise NotImplementedError


class AsyncAgents:
    def __init__(self, http: AsyncHttpClient):
        self._http = http

    async def register(
        self,
        name: str,
        *,
        description: str | None = None,
        self_asserted: dict[str, str] | None = None,
    ) -> Agent:
        raise NotImplementedError

    async def get(self, asid: str) -> Agent:
        raise NotImplementedError

    def list(self, *, limit: int | None = None) -> AsyncIterator[Agent]:
        raise NotImplementedError

    async def suspend(self, asid: str, *, reason: str | None = None) -> Agent:
        raise NotImplementedError

    async def resume(self, asid: str) -> Agent:
        raise NotImplementedError

    async def revoke(self, asid: str, *, reason: str | None = None) -> Agent:
        raise NotImplementedError
