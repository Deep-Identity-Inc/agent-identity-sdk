"""``client.operator``: read-only operator state."""

from __future__ import annotations

from .._models import VocStatus
from ..internal._http import AsyncHttpClient, HttpClient


class Operator:
    def __init__(self, http: HttpClient):
        self._http = http

    def voc(self) -> VocStatus:
        raise NotImplementedError


class AsyncOperator:
    def __init__(self, http: AsyncHttpClient):
        self._http = http

    async def voc(self) -> VocStatus:
        raise NotImplementedError
