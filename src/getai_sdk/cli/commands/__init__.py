"""argparse handlers. Sync: each parses args, calls ``run_async`` once, and prints."""

from __future__ import annotations

import argparse

from . import agents, auth, keys, lookup, voc


def build_parser() -> argparse.ArgumentParser:
    """Assemble the ``getai`` parser from every command module's ``register`` function."""
    parser = argparse.ArgumentParser(prog="getai")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # DOCS: Command registrations
    lookup.register(subparsers)
    auth.register(subparsers)
    voc.register(subparsers)
    agents.register(subparsers)
    keys.register(subparsers)

    return parser
