"""Where the login token is stored (open item: OS keychain or config file)."""

from __future__ import annotations


def load_token() -> str | None:
    raise NotImplementedError


def save_token(token: str) -> None:
    raise NotImplementedError


def delete_token() -> None:
    raise NotImplementedError
