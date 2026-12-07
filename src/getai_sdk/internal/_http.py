"""
Internal http clients for every request the SDK makes to the deepidv open api.

``HttpClient`` (sync) and ``AsyncHttpClient`` (async) share one I/O-free core
(``_HttpCore``) that owns URL building, headers, the retry policy and backoff.
The two subclasses only differ in the httpx client they wrap and how they sleep.

Authentication is pluggable: any ``httpx.Auth`` can be passed in (``ApiKeyAuth`` sends
the organization API key in the ``x-api-key`` header), or none at all for public
endpoints such as the lookup.
"""

from __future__ import annotations

import email.utils
import math
import os
import random
import time
import uuid
from collections.abc import Generator
from datetime import timezone
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeVar, cast, overload
from urllib.parse import urlparse

import anyio
import httpx

from .._errors import GetaiError, TransportError, error_from_response

if TYPE_CHECKING:
    from ._operation import Operation

DEFAULT_BASE_URL = "https://api.deepidv.com/v1"
DEFAULT_MCP_BASE_URL = "https://mcp.deepidv.com"
DEFAULT_PROOF_API = "https://api.proof.deepidv.com"

# Environment variables that point the SDK at another environment (staging, dev).
BASE_URL_ENV = "GETAI_BASE_URL"
MCP_BASE_URL_ENV = "GETAI_MCP_BASE_URL"
PROOF_API_ENV = "GETAI_PROOF_API"


def env_url(name: str, default: str) -> str:
    """The URL in the environment variable ``name`` if it is set and not empty, else ``default``."""
    return os.environ.get(name) or default


DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 2

#
# Retry policy
#

RETRY_STATUS_CODES = frozenset({429, 502, 503, 504})

# Methods that are safe to repeat. POST and PATCH are retried only when the call
# carries an Idempotency-Key.
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})

BACKOFF_BASE = 0.5
BACKOFF_MAX = 8.0
RETRY_AFTER_MAX = 30.0

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

#
# Types
#

HttpMethodType = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


class SupportsFromDict(Protocol):
    """A response model: anything that can build itself from the decoded JSON body."""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Any: ...


T = TypeVar("T", bound=SupportsFromDict)


def _sdk_version() -> str:
    try:
        return version("getai-sdk")
    except PackageNotFoundError:
        return "unknown"


class ApiKeyAuth(httpx.Auth):
    """Authenticates a request with an organization API key (``x-api-key``)."""

    def __init__(self, api_key: str):
        if not api_key:
            raise GetaiError("api_key must be a non-empty string")

        self._api_key = api_key

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        request.headers["x-api-key"] = self._api_key

        yield request

    def __repr__(self) -> str:
        return f"{type(self).__name__}(api_key='***')"


class _HttpCore:
    """I/O-free pieces shared by the sync and async clients."""

    def __init__(
        self,
        *,
        auth: httpx.Auth | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ):
        if max_retries < 0:
            raise GetaiError("max_retries must be >= 0")

        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise GetaiError("timeout must be a number of seconds")

        if not math.isfinite(timeout) or timeout <= 0:
            raise GetaiError("timeout must be greater than 0")

        parsed = urlparse(base_url)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise GetaiError(f"Invalid base_url: {base_url!r}")

        if parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise GetaiError("base_url must not carry a query, a fragment or credentials")

        # The API key must never travel over plain http to a remote host.
        if parsed.scheme != "https" and parsed.hostname not in _LOCAL_HOSTS:
            raise GetaiError("base_url must use https unless it points at localhost")

        self._auth = auth
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._max_retries = max_retries
        self._headers = {
            "User-Agent": f"getai-sdk/{_sdk_version()}",
            "Accept": "application/json",
        }

    @property
    def base_url(self) -> str:
        return self._base_url

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{path.lstrip('/')}"

    def _build_headers(
        self, idempotency_key: str | None, extra: dict[str, str] | None = None
    ) -> dict[str, str]:
        headers = dict(self._headers)

        # Extra headers override the client defaults but never the idempotency key,
        # which the caller controls through the ``idempotency_key`` flag.
        if extra:
            headers.update(extra)

        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key

        return headers

    @staticmethod
    def _new_idempotency_key(required: bool) -> str | None:
        # Generated once per logical call so every retry reuses the same key.
        return str(uuid.uuid4()) if required else None

    @staticmethod
    def _can_retry_method(method: str, idempotency_key: str | None) -> bool:
        return method in IDEMPOTENT_METHODS or idempotency_key is not None

    def _should_retry_response(
        self, response: httpx.Response, method: str, idempotency_key: str | None, attempt: int
    ) -> bool:
        return (
            attempt < self._max_retries
            and response.status_code in RETRY_STATUS_CODES
            and self._can_retry_method(method, idempotency_key)
        )

    def _should_retry_error(self, method: str, idempotency_key: str | None, attempt: int) -> bool:
        return attempt < self._max_retries and self._can_retry_method(method, idempotency_key)

    @staticmethod
    def _parse_retry_after(response: httpx.Response) -> float | None:
        raw = response.headers.get("retry-after")

        if raw is None:
            return None

        try:
            return max(0.0, float(raw))
        except ValueError:
            pass

        try:
            when = email.utils.parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None

        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)

        return max(0.0, when.timestamp() - time.time())

    def _backoff_delay(self, attempt: int, response: httpx.Response | None = None) -> float:
        if response is not None:
            retry_after = self._parse_retry_after(response)

            if retry_after is not None:
                return min(retry_after, RETRY_AFTER_MAX)

        # Exponential backoff with jitter: half to full of the computed delay.
        delay = min(BACKOFF_BASE * (2**attempt), BACKOFF_MAX)

        return delay * (0.5 + random.random() / 2)

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_success:
            return

        body: Any

        try:
            body = response.json()
        except ValueError:
            body = response.text

        code: str | None = None
        message = response.reason_phrase

        if isinstance(body, dict):
            code = body.get("code") if isinstance(body.get("code"), str) else None
            raw = body.get("error") or body.get("message")

            if isinstance(raw, str):
                message = raw
        elif isinstance(body, str) and body:
            message = body[:200]

        raise error_from_response(
            response.status_code,
            message,
            code=code,
            body=body,
            retry_after=_HttpCore._parse_retry_after(response),
        )

    @classmethod
    def _parse_model(cls, response: httpx.Response, model: type[T]) -> T:
        cls._raise_for_status(response)

        try:
            data = response.json()
        except ValueError as err:
            raise TransportError(f"Response for {model.__name__} was not valid JSON") from err

        if not isinstance(data, dict):
            raise TransportError(f"Response for {model.__name__} was not a JSON object")

        try:
            return cast("T", model.from_dict(data))
        except (KeyError, TypeError, ValueError) as err:
            raise TransportError(
                f"Response did not match {model.__name__}: {type(err).__name__}: {err}"
            ) from err

    @staticmethod
    def _transport_error(method: str, url: str, err: Exception) -> TransportError:
        # Only the kind of failure: the text of a transport error can quote the request,
        # headers included, and the API key is one of them.
        return TransportError(f"{method} {url} failed: {type(err).__name__}")

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self._base_url!r}, auth={self._auth!r})"


class HttpClient(_HttpCore):
    """
    Internal synchronous http client for all requests made to the deepidv open
    api server via httpx.

    Without ``model``, ``request`` returns the final ``httpx.Response`` whatever its
    status. With ``model``, it raises an ``APIError`` subclass on a non-2xx status and
    otherwise returns ``model.from_dict(body)``. Either way it raises ``TransportError``
    when the request could not be completed at all (transport failure after the
    retries are used up).
    """

    def __init__(
        self,
        *,
        auth: httpx.Auth | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ):
        super().__init__(auth=auth, base_url=base_url, timeout=timeout, max_retries=max_retries)

        # Redirects are never followed, so the API key can't leak to another host.
        self._client = httpx.Client(auth=auth, timeout=timeout, follow_redirects=False)

    @overload
    def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: type[T],
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T: ...

    @overload
    def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> httpx.Response: ...

    def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: type[T] | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T | httpx.Response:
        url = self._url(path)
        key = self._new_idempotency_key(idempotency_key)
        merged_headers = self._build_headers(key, headers)

        attempt = 0

        while True:
            try:
                response = self._client.request(
                    method, url, json=json, params=params, headers=merged_headers
                )
            except (httpx.RequestError, httpx.InvalidURL) as err:
                if not self._should_retry_error(method, key, attempt):
                    raise self._transport_error(method, url, err) from err

                time.sleep(self._backoff_delay(attempt))
                attempt += 1

                continue

            if not self._should_retry_response(response, method, key, attempt):
                return response if model is None else self._parse_model(response, model)

            delay = self._backoff_delay(attempt, response)
            response.close()
            time.sleep(delay)
            attempt += 1

    def run(self, operation: Operation[T]) -> T:
        """Execute a pure ``Operation`` and return its parsed model."""
        return self.request(
            operation.method,
            operation.path,
            model=operation.model,
            json=operation.json,
            params=operation.params,
            headers=operation.headers,
            idempotency_key=operation.idempotency_key,
        )

    @overload
    def get(
        self,
        path: str,
        *,
        model: type[T],
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> T: ...

    @overload
    def get(
        self,
        path: str,
        *,
        model: None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response: ...

    def get(
        self,
        path: str,
        *,
        model: type[T] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> T | httpx.Response:
        return self.request("GET", path, model=model, params=params, headers=headers)

    @overload
    def post(
        self,
        path: str,
        *,
        model: type[T],
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T: ...

    @overload
    def post(
        self,
        path: str,
        *,
        model: None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> httpx.Response: ...

    def post(
        self,
        path: str,
        *,
        model: type[T] | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T | httpx.Response:
        return self.request(
            "POST",
            path,
            model=model,
            json=json,
            params=params,
            headers=headers,
            idempotency_key=idempotency_key,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


class AsyncHttpClient(_HttpCore):
    """Internal asynchronous http client. Same behavior as ``HttpClient``."""

    def __init__(
        self,
        *,
        auth: httpx.Auth | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ):
        super().__init__(auth=auth, base_url=base_url, timeout=timeout, max_retries=max_retries)

        self._client = httpx.AsyncClient(auth=auth, timeout=timeout, follow_redirects=False)

    @overload
    async def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: type[T],
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T: ...

    @overload
    async def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> httpx.Response: ...

    async def request(
        self,
        method: HttpMethodType,
        path: str,
        *,
        model: type[T] | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T | httpx.Response:
        url = self._url(path)
        key = self._new_idempotency_key(idempotency_key)
        merged_headers = self._build_headers(key, headers)

        attempt = 0

        while True:
            try:
                response = await self._client.request(
                    method, url, json=json, params=params, headers=merged_headers
                )
            except (httpx.RequestError, httpx.InvalidURL) as err:
                if not self._should_retry_error(method, key, attempt):
                    raise self._transport_error(method, url, err) from err

                await anyio.sleep(self._backoff_delay(attempt))
                attempt += 1

                continue

            if not self._should_retry_response(response, method, key, attempt):
                return response if model is None else self._parse_model(response, model)

            delay = self._backoff_delay(attempt, response)
            await response.aclose()
            await anyio.sleep(delay)
            attempt += 1

    async def run(self, operation: Operation[T]) -> T:
        """Execute a pure ``Operation`` and return its parsed model."""
        return await self.request(
            operation.method,
            operation.path,
            model=operation.model,
            json=operation.json,
            params=operation.params,
            headers=operation.headers,
            idempotency_key=operation.idempotency_key,
        )

    @overload
    async def get(
        self,
        path: str,
        *,
        model: type[T],
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> T: ...

    @overload
    async def get(
        self,
        path: str,
        *,
        model: None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response: ...

    async def get(
        self,
        path: str,
        *,
        model: type[T] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> T | httpx.Response:
        return await self.request("GET", path, model=model, params=params, headers=headers)

    @overload
    async def post(
        self,
        path: str,
        *,
        model: type[T],
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T: ...

    @overload
    async def post(
        self,
        path: str,
        *,
        model: None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> httpx.Response: ...

    async def post(
        self,
        path: str,
        *,
        model: type[T] | None = None,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotency_key: bool = False,
    ) -> T | httpx.Response:
        return await self.request(
            "POST",
            path,
            model=model,
            json=json,
            params=params,
            headers=headers,
            idempotency_key=idempotency_key,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> AsyncHttpClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()
