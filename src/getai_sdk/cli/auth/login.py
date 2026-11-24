"""``getai login`` / ``getai logout``: authorization code with PKCE and a loopback redirect."""

from __future__ import annotations


async def login() -> None:
    """Open the browser, listen on a loopback port, exchange the code, store the token."""
    raise NotImplementedError


def logout() -> None:
    """Delete the stored token."""
    raise NotImplementedError
