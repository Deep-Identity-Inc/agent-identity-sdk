"""Commands: login|logout."""

from __future__ import annotations

import argparse
from datetime import datetime

from ..._errors import GetaiError
from ...internal._http import (
    BASE_URL_ENV,
    DEFAULT_BASE_URL,
    DEFAULT_MCP_BASE_URL,
    MCP_BASE_URL_ENV,
    env_url,
)
from .._async import run_async
from ..auth import login as auth_login
from ..output.printer import print_error


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    login_parser = subparsers.add_parser("login", help="Login via your deepidv account")
    logout_parser = subparsers.add_parser("logout", help="Logout of the current session")

    login_parser.add_argument(
        "--base-url",
        default=env_url(BASE_URL_ENV, DEFAULT_BASE_URL),
        help="API base url to log in against (default: $GETAI_BASE_URL or %(default)s)",
    )

    login_parser.add_argument(
        "--oauth-url",
        default=env_url(MCP_BASE_URL_ENV, DEFAULT_MCP_BASE_URL),
        help=(
            "OAuth server (the MCP gateway) to sign in at "
            "(default: $GETAI_MCP_BASE_URL or %(default)s)"
        ),
    )

    login_parser.set_defaults(handler=run_login)
    logout_parser.set_defaults(handler=run_logout)


def run_login(args: argparse.Namespace) -> int:
    try:
        run_async(login(args.base_url, args.oauth_url))
    except GetaiError as err:
        print_error(str(err))

        return 1

    return 0


def run_logout(args: argparse.Namespace) -> int:
    try:
        run_async(logout())
    except GetaiError as err:
        print_error(str(err))

        return 1

    return 0


async def login(base_url: str = DEFAULT_BASE_URL, oauth_url: str = DEFAULT_MCP_BASE_URL) -> None:
    result = await auth_login.login(base_url, oauth_url, announce=print)
    who = result.username or "your account"
    role = f" ({result.role})" if result.role else ""
    ends = datetime.fromtimestamp(result.session_expires_at).strftime("%Y-%m-%d")

    organization = f" in organization {result.organization_id}" if result.organization_id else ""

    print(f"Logged in as {who}{role}{organization}. Session ends {ends}.")


async def logout() -> None:
    result = await auth_login.logout()

    if not result.was_logged_in:
        print("Not logged in")

        return

    if result.revoke_error:
        print(f"Warning: could not end the session on the server: {result.revoke_error}")

    print("Logged out")
