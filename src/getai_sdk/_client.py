from __future__ import annotations

from typing import Any

import httpx

from ._resources.agents import Agents, AsyncAgents
from ._resources.keys import AsyncKeys, Keys
from .internal._config import ClientSettings, resolve_api_key, resolve_settings
from .internal._http import ApiKeyAuth, AsyncHttpClient, HttpClient


class _BaseClient:
    """
    Shared by the sync and async clients: holds the resolved settings and builds the
    keyword arguments for the http client. Each subclass owns its own http client,
    resources and lifecycle (close vs aclose).
    """

    def __init__(self, settings: ClientSettings):
        self._settings = settings

    def _http_kwargs(self, auth: httpx.Auth) -> dict[str, Any]:
        return {
            "auth": auth,
            "base_url": self._settings.base_url,
            "timeout": self._settings.timeout,
            "max_retries": self._settings.max_retries,
        }

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self._settings.base_url!r})"


class GetaiClient(_BaseClient):
    """
    Core sync getai class with operations for agent actions and key operations
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ):
        settings = resolve_settings(base_url=base_url, timeout=timeout, max_retries=max_retries)

        self._setup(ApiKeyAuth(resolve_api_key(api_key)), settings)

    @classmethod
    def _from_auth(
        cls,
        auth: httpx.Auth,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> GetaiClient:
        """Private factory for callers that bring their own auth (no API key)."""
        client = cls.__new__(cls)
        settings = resolve_settings(base_url=base_url, timeout=timeout, max_retries=max_retries)

        client._setup(auth, settings)

        return client

    def _setup(self, auth: httpx.Auth, settings: ClientSettings) -> None:
        _BaseClient.__init__(self, settings)

        self._http = HttpClient(**self._http_kwargs(auth))
        self.agents = Agents(self._http)
        self.keys = Keys(self._http)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GetaiClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class AsyncGetaiClient(_BaseClient):
    """
    Core async getai class with operations for agent actions and key operations
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ):
        settings = resolve_settings(base_url=base_url, timeout=timeout, max_retries=max_retries)

        self._setup(ApiKeyAuth(resolve_api_key(api_key)), settings)

    @classmethod
    def _from_auth(
        cls,
        auth: httpx.Auth,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncGetaiClient:
        """Private factory for callers that bring their own auth (no API key)."""
        client = cls.__new__(cls)
        settings = resolve_settings(base_url=base_url, timeout=timeout, max_retries=max_retries)

        client._setup(auth, settings)

        return client

    def _setup(self, auth: httpx.Auth, settings: ClientSettings) -> None:
        _BaseClient.__init__(self, settings)

        self._http = AsyncHttpClient(**self._http_kwargs(auth))
        self.agents = AsyncAgents(self._http)
        self.keys = AsyncKeys(self._http)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncGetaiClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()
