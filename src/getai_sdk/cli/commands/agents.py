"""Commands: agents register|show|list|update|suspend|resume|revoke."""

from __future__ import annotations

import argparse


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    raise NotImplementedError
