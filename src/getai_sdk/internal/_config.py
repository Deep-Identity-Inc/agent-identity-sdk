"""
Resolution of the getai client's configuration: the API key and the client settings.

The key and the settings are resolved separately. The key is a credential and is
turned into an auth object by the client; the settings are plain values. The CLI
skips the key entirely and supplies its own auth object (a login token).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .._errors import GetaiError
from ._http import BASE_URL_ENV, DEFAULT_BASE_URL, DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, env_url


@dataclass(frozen=True)
class ClientSettings:
    base_url: str = DEFAULT_BASE_URL
    timeout: float = DEFAULT_TIMEOUT
    max_retries: int = DEFAULT_MAX_RETRIES


def resolve_api_key(api_key: str | None = None) -> str:
    """The ``api_key`` argument, else ``GETAI_API_KEY``. Raises ``GetaiError`` if neither is set."""
    resolved = api_key if api_key is not None else os.getenv("GETAI_API_KEY")

    if resolved is None:
        raise GetaiError(
            "No api_key was passed to the client and GETAI_API_KEY was not found in the environment"
        )

    return resolved


def resolve_settings(
    *,
    base_url: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
) -> ClientSettings:
    """Fill every setting the caller left as ``None``: ``GETAI_BASE_URL`` or the default."""
    return ClientSettings(
        base_url=base_url if base_url is not None else env_url(BASE_URL_ENV, DEFAULT_BASE_URL),
        timeout=timeout if timeout is not None else DEFAULT_TIMEOUT,
        max_retries=max_retries if max_retries is not None else DEFAULT_MAX_RETRIES,
    )
