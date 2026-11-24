"""``client.keys``: thin wrappers that run operations from ``internal.ops.keys``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .._models import Key
from ..internal._http import AsyncHttpClient, HttpClient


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
        raise NotImplementedError

    def list(self, asid: str) -> list[Key]:
        raise NotImplementedError

    def revoke(self, asid: str, kid: str, *, reason: str | None = None) -> Key:
        raise NotImplementedError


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
        raise NotImplementedError

    async def list(self, asid: str) -> list[Key]:
        raise NotImplementedError

    async def revoke(self, asid: str, kid: str, *, reason: str | None = None) -> Key:
        raise NotImplementedError
