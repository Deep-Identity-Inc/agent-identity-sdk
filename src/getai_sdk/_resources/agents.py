"""``client.agents``: thin wrappers that run operations from ``internal.ops.agents``."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

from .._errors import TransportError
from .._models import Agent, AgentPage, AgentStatus
from ..internal._http import AsyncHttpClient, HttpClient
from ..internal.ops.agents import (
    get_agent,
    list_agents_page,
    register_agent,
    resume_agent,
    revoke_agent,
    suspend_agent,
)


class AgentList:
    """
    The AI agents of the organization. Iterating follows the registry's cursor until the
    last page; ``pages()`` yields one ``AgentPage`` at a time. Nothing is requested until
    the first page is read.
    """

    def __init__(self, http: HttpClient, *, status: AgentStatus | None, limit: int | None):
        self._http = http
        self._status: AgentStatus | None = status
        self._limit: int | None = limit

    def pages(self) -> Iterator[AgentPage]:
        cursor: str | None = None
        seen: set[str] = set()

        while True:
            page = self._http.run(
                list_agents_page(cursor=cursor, limit=self._limit, status=self._status)
            )

            yield page

            if page.next_cursor is None:
                return

            if page.next_cursor in seen:
                raise TransportError("The server returned the same page cursor twice")

            seen.add(page.next_cursor)

            cursor = page.next_cursor

    def __iter__(self) -> Iterator[Agent]:
        for page in self.pages():
            yield from page.items


class AsyncAgentList:
    """Async version of ``AgentList``."""

    def __init__(self, http: AsyncHttpClient, *, status: AgentStatus | None, limit: int | None):
        self._http = http
        self._status: AgentStatus | None = status
        self._limit: int | None = limit

    async def pages(self) -> AsyncIterator[AgentPage]:
        cursor: str | None = None
        seen: set[str] = set()

        while True:
            page = await self._http.run(
                list_agents_page(cursor=cursor, limit=self._limit, status=self._status)
            )

            yield page

            if page.next_cursor is None:
                return

            if page.next_cursor in seen:
                raise TransportError("The server returned the same page cursor twice")

            seen.add(page.next_cursor)

            cursor = page.next_cursor

    async def __aiter__(self) -> AsyncIterator[Agent]:
        async for page in self.pages():
            for agent in page.items:
                yield agent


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
        return self._http.run(
            register_agent(name, description=description, self_asserted=self_asserted)
        )

    def get(self, asid: str) -> Agent:
        return self._http.run(get_agent(asid))

    def list(self, *, status: AgentStatus | None = None, limit: int | None = None) -> AgentList:
        """``limit`` is the page size (1 to 50); iteration still covers every page."""
        return AgentList(self._http, status=status, limit=limit)

    def suspend(self, asid: str, *, reason: str | None = None) -> Agent:
        return self._http.run(suspend_agent(asid, reason=reason))

    def resume(self, asid: str) -> Agent:
        return self._http.run(resume_agent(asid))

    def revoke(self, asid: str, *, reason: str | None = None) -> Agent:
        return self._http.run(revoke_agent(asid, reason=reason))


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
        return await self._http.run(
            register_agent(name, description=description, self_asserted=self_asserted)
        )

    async def get(self, asid: str) -> Agent:
        return await self._http.run(get_agent(asid))

    def list(
        self, *, status: AgentStatus | None = None, limit: int | None = None
    ) -> AsyncAgentList:
        """``limit`` is the page size (1 to 50); iteration still covers every page."""
        return AsyncAgentList(self._http, status=status, limit=limit)

    async def suspend(self, asid: str, *, reason: str | None = None) -> Agent:
        return await self._http.run(suspend_agent(asid, reason=reason))

    async def resume(self, asid: str) -> Agent:
        return await self._http.run(resume_agent(asid))

    async def revoke(self, asid: str, *, reason: str | None = None) -> Agent:
        return await self._http.run(revoke_agent(asid, reason=reason))
