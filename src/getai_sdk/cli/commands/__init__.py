"""argparse handlers. Sync: each parses args, calls ``run_async`` once, and prints."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    """Assemble the ``getai`` parser from every command module's ``register`` function."""
    raise NotImplementedError
