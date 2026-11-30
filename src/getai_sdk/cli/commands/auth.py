"""Commands: login|logout."""

from __future__ import annotations

import argparse


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    login_parser = subparsers.add_parser("login", help="Login via your deepidv account")
    logout_parser = subparsers.add_parser("logout", help="Logout of the current session")

    login_parser.set_defaults(handler=run_login)
    logout_parser.set_defaults(handler=run_logout)


def run_login(args: argparse.Namespace) -> int:
    raise NotImplementedError


def run_logout(args: argparse.Namespace) -> int:
    raise NotImplementedError


async def login():
    pass


async def logout():
    pass
