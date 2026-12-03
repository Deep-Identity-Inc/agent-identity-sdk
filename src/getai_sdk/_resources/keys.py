"""``client.keys``: thin wrappers that run operations from ``internal.ops.keys``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .._models import Key
from ..internal._http import AsyncHttpClient, HttpClient
from ..internal.ops.keys import add_key, list_keys, revoke_key


class Keys:
    def __init__(self, http: HttpClient):
        self._http = http

    def add(
        self,
        asid: str,
        public_jwk: dict[str, Any],
        *,
        expires_at: datetime | None = None,
        label: str | None = None,
    ) -> Key:
        """``expires_at`` defaults to the longest the registry allows (90 days)."""
        return self._http.run(add_key(asid, public_jwk, expires_at=expires_at, label=label))

    def list(self, asid: str) -> list[Key]:
        return self._http.run(list_keys(asid)).items

    def revoke(self, asid: str, kid: str, *, reason: str | None = None) -> Key:
        return self._http.run(revoke_key(asid, kid, reason=reason))


class AsyncKeys:
    def __init__(self, http: AsyncHttpClient):
        self._http = http

    async def add(
        self,
        asid: str,
        public_jwk: dict[str, Any],
        *,
        expires_at: datetime | None = None,
        label: str | None = None,
    ) -> Key:
        """``expires_at`` defaults to the longest the registry allows (90 days)."""
        return await self._http.run(add_key(asid, public_jwk, expires_at=expires_at, label=label))

    async def list(self, asid: str) -> list[Key]:
        return (await self._http.run(list_keys(asid))).items

    async def revoke(self, asid: str, kid: str, *, reason: str | None = None) -> Key:
        return await self._http.run(revoke_key(asid, kid, reason=reason))
