"""Bridge so sync command handlers can run the async core. The user never sees async."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

R = TypeVar("R")


def run_async(coro: Coroutine[Any, Any, R]) -> R:
    """Run one coroutine to completion on a fresh event loop (one per command)."""
    return asyncio.run(coro)
