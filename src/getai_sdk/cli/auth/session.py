"""
The login session: hands out a valid access token and refreshes it in the background.

Two ``getai`` processes refreshing at once would send the same single-use refresh token; the
second looks like a replay and the server revokes the whole login. So the check-and-refresh
runs under an exclusive lock on ``credentials.lock``, and the new tokens are saved before
either is used (the old refresh token is already dead on the server).

The session never starts a browser flow. Without a usable login it raises
``AuthenticationError`` and the person runs ``getai login``.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import filelock
import httpx

from ..._errors import AuthenticationError, GetaiError
from . import oauth_api, token_store
from .token_store import Credentials

# Refresh when the access token has less than this many seconds left.
REFRESH_MARGIN_SECONDS = 60
LOCK_TIMEOUT_SECONDS = 30.0

NOT_LOGGED_IN = "Not logged in. Run `getai login`."
SESSION_EXPIRED = "Session expired. Run `getai login`."


def new_lock() -> filelock.AsyncFileLock:
    """The exclusive lock shared by refresh, login and logout."""
    token_store.ensure_config_dir()

    return filelock.AsyncFileLock(token_store.lock_path(), timeout=LOCK_TIMEOUT_SECONDS, mode=0o600)


@asynccontextmanager
async def locked() -> AsyncIterator[None]:
    lock = new_lock()

    try:
        async with lock:
            yield
    except filelock.Timeout as err:
        raise GetaiError(
            "Another getai process is updating the login. Try again in a moment."
        ) from err


class Session:
    def __init__(self, *, timeout: float = 30.0):
        self._timeout = timeout

    async def current(self) -> Credentials:
        """Credentials whose access token is valid for at least a minute."""
        credentials = _usable()

        if not _needs_refresh(credentials):
            return credentials

        async with locked():
            # Another process may have refreshed while this one waited for the lock.
            credentials = _usable()

            if not _needs_refresh(credentials):
                return credentials

            return await self._refresh(credentials)

    async def _refresh(self, credentials: Credentials) -> Credentials:
        # Taken before the request so the stored expiry is never later than the real one.
        requested_at = int(time.time())

        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False) as client:
            try:
                tokens = await oauth_api.refresh(
                    client, credentials.oauth_url, refresh_token=credentials.refresh_token
                )
            except AuthenticationError as err:
                if err.code == oauth_api.INVALID_GRANT:
                    token_store.delete()

                    raise AuthenticationError(SESSION_EXPIRED) from None

                raise

        refreshed = Credentials(
            access_token=tokens.access_token,
            access_expires_at=requested_at + tokens.expires_in,
            refresh_token=tokens.refresh_token,
            # The session end is fixed at login; refreshing never extends it.
            session_expires_at=credentials.session_expires_at,
            client_id=credentials.client_id,
            api_base_url=credentials.api_base_url,
            oauth_url=credentials.oauth_url,
        )

        # Saved before the caller can use either token.
        token_store.save(refreshed)

        return refreshed


def _usable() -> Credentials:
    credentials = token_store.load()

    if credentials is None:
        raise AuthenticationError(NOT_LOGGED_IN)

    if credentials.session_expires_at <= time.time():
        raise AuthenticationError(SESSION_EXPIRED)

    return credentials


def _needs_refresh(credentials: Credentials) -> bool:
    return credentials.access_expires_at - time.time() <= REFRESH_MARGIN_SECONDS
