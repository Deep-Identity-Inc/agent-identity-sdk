"""Commands: lookup <asid>."""

from __future__ import annotations

import argparse

from ..._lookup import async_lookup
from .._async import run_async


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    parser = subparsers.add_parser("lookup", help="Look up an ASID (public, no login)")
    parser.add_argument("asid", help="The ASID to look up")
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    record = run_async(async_lookup(args.asid))

    if record is None:
        print(f"No AI agent found for {args.asid}")

        return 1

    print(record)

    return 0
