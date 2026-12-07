"""What every command handler shares: run one coroutine, and report errors the same way."""

from __future__ import annotations

import argparse
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from ..._errors import APIError, GetaiError, TransportError, VocRequiredError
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


def settle_new_key_file(out: str, asid: str, err: BaseException) -> None:
    """
    Decide what happens to the private key file of a key whose registration just failed, from
    inside the ``except`` block. A refusal by the registry (or by input checks, before any
    request) means the key is not registered, so the file is removed. When the outcome is
    unknown (the network failed, the command was interrupted) the key may be registered, so
    the file is kept: deleting it could lock the AI agent out.
    """
    if isinstance(err, APIError):
        Path(out).unlink(missing_ok=True)

        return

    if isinstance(err, TransportError):
        raise TransportError(
            f"The request did not finish, so the new key may or may not be registered on {asid}. "
            f"The private key was kept at {out}. Run `getai keys list {asid}`: if the key is not "
            "listed, delete the file."
        ) from None
