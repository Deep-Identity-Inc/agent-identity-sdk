"""Commands: voc."""

from __future__ import annotations

import argparse

from ..._errors import GetaiError
from ...internal.ops.operator import get_voc
from .._async import run_async
from ..auth.client import authenticated_client


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    parser = subparsers.add_parser("voc", help="Show whether your organization's VOC is satisfied")
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    try:
        return run_async(voc())
    except GetaiError as err:
        print(err)

        return 1


async def voc() -> int:
    """Print the VOC status. Exits 0 when satisfied and 1 when not, so scripts can branch on it."""
    async with authenticated_client() as client:
        status = await client._http.run(get_voc())

    checked = status.checked_at.strftime("%Y-%m-%d %H:%M UTC") if status.checked_at else "never"

    if status.satisfied:
        print(f"VOC satisfied (last checked {checked})")

        return 0

    print(f"VOC not satisfied (last checked {checked})")
    print("Complete your verification in the deepidv Back Office, then run this again.")

    return 1
