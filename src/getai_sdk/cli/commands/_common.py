"""What every command handler shares: run one coroutine, and report errors the same way."""

from __future__ import annotations

import argparse
from collections.abc import Coroutine
from typing import Any

from ..._errors import GetaiError, VocRequiredError
from .._async import run_async
from ..output.printer import print_error


def add_json_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json", action="store_true", dest="json_output", help="Print JSON instead of text"
    )


def execute(coro: Coroutine[Any, Any, int]) -> int:
    """Run a command and return its exit code: the coroutine's own, or 1 for any SDK error."""
    try:
        return run_async(coro)
    except VocRequiredError as err:
        print_error(str(err))

        if err.reason:
            print_error(f"Reason: {err.reason}")

        print_error("Complete your verification in the deepidv Back Office, then try again.")

        return 1
    except GetaiError as err:
        print_error(str(err))

        return 1
