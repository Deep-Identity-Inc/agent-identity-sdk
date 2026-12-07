"""``getai login`` / ``getai logout``: authorization code with PKCE and a loopback redirect."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import secrets
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from ..._errors import AuthenticationError, GetaiError
from . import oauth_api, token_store
from .session import locked
from .token_store import Credentials

LOGIN_TIMEOUT_SECONDS = 300.0
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60

LOOPBACK_HOST = "127.0.0.1"
CALLBACK_PATH = "/callback"

_REQUEST_READ_TIMEOUT = 5.0
_MAX_REQUEST_BYTES = 16 * 1024

_PAGE = (
    "<!doctype html><html><head><meta charset='utf-8'><title>getai</title></head>"
    "<body style='font-family:sans-serif;max-width:32rem;margin:4rem auto'>"
    "<h2>{title}</h2><p>{body}</p></body></html>"
)


@dataclass(frozen=True)
class LoginResult:
    username: str | None
    role: str | None
    organization_id: str | None
    session_expires_at: int


@dataclass(frozen=True)
class LogoutResult:
    was_logged_in: bool
    revoke_error: str | None = None


#
# Login
#


async def login(
    api_base_url: str,
    oauth_url: str,
    *,
    announce: Callable[[str], None] = print,
    open_browser: Callable[[str], bool] = webbrowser.open,
    timeout: float = LOGIN_TIMEOUT_SECONDS,
) -> LoginResult:
    """Open the browser, listen on a loopback port, exchange the code, store the tokens."""
    oauth_url = oauth_api.normalize_oauth_url(oauth_url)

    verifier = _random_urlsafe(32)
    state = _random_urlsafe(32)
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())

    async with _CallbackListener(state) as listener:
        url = _authorize_url(oauth_url, listener.redirect_uri, state=state, challenge=challenge)

        if not await asyncio.to_thread(_safe_open, open_browser, url):
            announce(f"Could not open a browser. Open this URL to sign in:\n\n  {url}\n")
        else:
            announce("Opened your browser to sign in. Waiting for you to finish...")

        code = await listener.wait_for_code(timeout)

    # Taken before the exchange so the session end is never later than the server's.
    requested_at = int(time.time())

    async with locked():
        previous = _load_quietly()

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            tokens = await oauth_api.exchange_code(
                client,
                oauth_url,
                code=code,
                redirect_uri=listener.redirect_uri,
                code_verifier=verifier,
            )

            session_expires_at = requested_at + SESSION_TTL_SECONDS

            token_store.save(
                Credentials(
                    access_token=tokens.access_token,
                    access_expires_at=requested_at + tokens.expires_in,
                    refresh_token=tokens.refresh_token,
                    session_expires_at=session_expires_at,
                    client_id=oauth_api.CLIENT_ID,
                    api_base_url=api_base_url,
                    oauth_url=oauth_url,
                )
            )

            # The new login replaces the old one. Revoked after the new one is safely saved,
            # and best effort: a failure here must not undo a successful login.
            if previous is not None:
                with contextlib.suppress(GetaiError):
                    await oauth_api.revoke(
                        client, previous.oauth_url, refresh_token=previous.refresh_token
                    )

    claims = _unverified_claims(tokens.access_token)

    return LoginResult(
        username=claims.get("preferred_username"),
        role=claims.get("role"),
        organization_id=claims.get("organization_id"),
        session_expires_at=session_expires_at,
    )


def _authorize_url(oauth_url: str, redirect_uri: str, *, state: str, challenge: str) -> str:
    query = urlencode(
        {
            "response_type": "code",
            "client_id": oauth_api.CLIENT_ID,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )

    return f"{oauth_url}{oauth_api.AUTHORIZE_PATH}?{query}"


def _safe_open(open_browser: Callable[[str], bool], url: str) -> bool:
    try:
        return bool(open_browser(url))
    except Exception:
        return False


class _CallbackListener:
    """A one-shot HTTP listener on 127.0.0.1 that answers only ``/callback``."""

    def __init__(self, state: str):
        self._state = state
        self._result: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._server: asyncio.Server | None = None

        self.redirect_uri = ""

    async def __aenter__(self) -> _CallbackListener:
        self._server = await asyncio.start_server(self._handle, LOOPBACK_HOST, 0)

        port = self._server.sockets[0].getsockname()[1]

        self.redirect_uri = f"http://{LOOPBACK_HOST}:{port}{CALLBACK_PATH}"

        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._server is not None:
            self._server.close()

            with contextlib.suppress(Exception):
                await self._server.wait_closed()

    async def wait_for_code(self, timeout: float) -> str:
        try:
            return await asyncio.wait_for(asyncio.shield(self._result), timeout)
        except asyncio.TimeoutError:
            raise GetaiError(
                f"Login timed out after {int(timeout // 60)} minutes. Run `getai login` again."
            ) from None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            status, page = await self._respond(reader)

            writer.write(
                (
                    f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n"
                    f"Content-Length: {len(page.encode())}\r\nCache-Control: no-store\r\n"
                    "Connection: close\r\n\r\n"
                ).encode()
                + page.encode()
            )

            await writer.drain()
        except Exception:
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()

    async def _respond(self, reader: asyncio.StreamReader) -> tuple[str, str]:
        try:
            head = await asyncio.wait_for(
                reader.readuntil(b"\r\n\r\n"), timeout=_REQUEST_READ_TIMEOUT
            )
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            return "400 Bad Request", _page("Bad request", "Nothing to see here.")

        parts = head[:_MAX_REQUEST_BYTES].split(b"\r\n", 1)[0].decode("latin-1").split(" ")

        if len(parts) < 2 or parts[0] != "GET":
            return "405 Method Not Allowed", _page("Not allowed", "Nothing to see here.")

        target = urlsplit(parts[1])

        # Anything but the callback (a favicon request, a port scan) is ignored: it neither
        # answers the login nor ends the wait.
        if target.path != CALLBACK_PATH:
            return "404 Not Found", _page("Not found", "Nothing to see here.")

        if self._result.done():
            return "400 Bad Request", _page("Already used", "This login link was already used.")

        query = {key: values[0] for key, values in parse_qs(target.query).items()}

        # A request that doesn't carry this login's state isn't an answer to it (a stray
        # request or another local program): it is refused and the wait goes on.
        if not hmac.compare_digest(query.get("state", ""), self._state):
            return "400 Bad Request", _page("Login failed", "This link is not for this login.")

        if "error" in query:
            message = query.get("error_description") or query["error"]

            self._result.set_exception(GetaiError(f"Login failed: {message}"))

            return "200 OK", _page("Login failed", "Return to your terminal for details.")

        code = query.get("code")

        if not code:
            self._result.set_exception(GetaiError("Login failed: no authorization code returned."))

            return "400 Bad Request", _page("Login failed", "You can close this tab.")

        self._result.set_result(code)

        return "200 OK", _page("You're logged in", "You can close this tab and return to the CLI.")


def _page(title: str, body: str) -> str:
    # Static text only: nothing from the request is reflected into the page.
    return _PAGE.format(title=title, body=body)


#
# Logout
#


async def logout() -> LogoutResult:
    """Revoke the session server-side, then delete the local file even if the revoke fails."""
    async with locked():
        try:
            credentials = token_store.load()
        except AuthenticationError:
            # An unreadable or unsafe file can't be trusted, so its tokens and URLs are never
            # used to call the server. The file must still go, and the user is told the
            # session was not revoked.
            return LogoutResult(
                was_logged_in=token_store.delete(),
                revoke_error=(
                    "the credentials file could not be trusted, so the session was not "
                    "revoked on the server"
                ),
            )

        if credentials is None:
            return LogoutResult(was_logged_in=False)

        revoke_error: str | None = None

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
                await oauth_api.revoke(
                    client, credentials.oauth_url, refresh_token=credentials.refresh_token
                )
        except (GetaiError, httpx.HTTPError) as err:
            revoke_error = str(err) or type(err).__name__

        token_store.delete()

        return LogoutResult(was_logged_in=True, revoke_error=revoke_error)


#
# Helpers
#


def _load_quietly() -> Credentials | None:
    try:
        return token_store.load()
    except AuthenticationError:
        return None


def _random_urlsafe(nbytes: int) -> str:
    return _b64url(secrets.token_bytes(nbytes))


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unverified_claims(access_token: str) -> dict[str, str]:
    """Display-only: who the token says it is for. Never used for any decision."""
    try:
        payload = access_token.split(".")[1]
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))

        return {k: v for k, v in decoded.items() if isinstance(v, str)}
    except (IndexError, ValueError):
        return {}
