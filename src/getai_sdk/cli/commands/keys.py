"""Commands: keys add|list|revoke|rotate."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from ..._agent_key import ALGS, AgentKey, Alg, jwk_from_public_key
from ..._errors import GetaiError, InvalidInputError
from ..._identity import AgentIdentity
from ...internal.ops.keys import MAX_KEY_LIFETIME
from ..auth.client import authenticated_client
from ..auth.session import Session
from ..output.printer import print_result
from ..output.prompts import confirm
from ._common import add_json_flag, execute, settle_new_key_file

DEFAULT_ALG: Alg = "EdDSA"
MAX_LIFETIME_DAYS = MAX_KEY_LIFETIME.days


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    parser = subparsers.add_parser("keys", help="Manage the keys of your AI agents")
    commands = parser.add_subparsers(dest="keys_command", required=True)

    listing = commands.add_parser("list", help="List an AI agent's keys")
    listing.add_argument("asid")
    add_json_flag(listing)
    listing.set_defaults(handler=run_list)

    add = commands.add_parser("add", help="Add a key to an AI agent")
    add.add_argument("asid")

    source = add.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--generate", action="store_true", help="Generate a key pair and write the private key"
    )
    source.add_argument(
        "--public-key", metavar="PATH", help="Add an existing public key (JWK JSON or PEM file)"
    )

    add.add_argument("--out", metavar="PATH", help="Where --generate writes the private key (PEM)")
    add.add_argument(
        "--alg",
        choices=ALGS,
        default=DEFAULT_ALG,
        help="Algorithm for --generate (default: %(default)s)",
    )
    add.add_argument("--label", help="A name for the key (up to 80 characters)")
    add.add_argument(
        "--expires-in-days",
        type=_lifetime_days,
        metavar="DAYS",
        help=f"Days until the key expires (1 to {MAX_LIFETIME_DAYS}, default {MAX_LIFETIME_DAYS})",
    )
    add_json_flag(add)
    add.set_defaults(handler=run_add)

    rotate = commands.add_parser(
        "rotate", help="Replace an AI agent's only active key with a new one, without downtime"
    )
    rotate.add_argument("asid")
    rotate.add_argument(
        "--out", required=True, metavar="PATH", help="Where the new private key goes"
    )
    rotate.add_argument(
        "--alg",
        choices=ALGS,
        default=DEFAULT_ALG,
        help="Algorithm of the new key (default: %(default)s)",
    )
    rotate.add_argument("--label", help="A name for the new key (up to 80 characters)")
    add_json_flag(rotate)
    rotate.set_defaults(handler=run_rotate)

    revoke = commands.add_parser("revoke", help="Revoke a key (permanent)")
    revoke.add_argument("asid")
    revoke.add_argument("kid")
    revoke.add_argument("--reason", help="Why (up to 500 characters)")
    revoke.add_argument("--yes", action="store_true", help="Don't ask for confirmation")
    add_json_flag(revoke)
    revoke.set_defaults(handler=run_revoke)


def _lifetime_days(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None

    if not 1 <= value <= MAX_LIFETIME_DAYS:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_LIFETIME_DAYS}")

    return value


#
# Synchronous handler wrappers
#


def run_list(args: argparse.Namespace) -> int:
    return execute(list_keys(args.asid, json_output=args.json_output))


def run_add(args: argparse.Namespace) -> int:
    expires_at = _expiry(args.expires_in_days)

    if args.generate:
        if args.out is None:
            return _usage_error("--generate needs --out PATH, where the private key is written")

        return execute(
            add_generated(
                args.asid,
                args.alg,
                args.out,
                label=args.label,
                expires_at=expires_at,
                json_output=args.json_output,
            )
        )

    if args.out is not None:
        return _usage_error("--out only goes with --generate")

    return execute(
        add_public(
            args.asid,
            args.public_key,
            label=args.label,
            expires_at=expires_at,
            json_output=args.json_output,
        )
    )


def run_revoke(args: argparse.Namespace) -> int:
    return execute(revoke(args.asid, args.kid, args.reason, args.yes, json_output=args.json_output))


def run_rotate(args: argparse.Namespace) -> int:
    return execute(
        rotate(args.asid, args.alg, args.out, label=args.label, json_output=args.json_output)
    )


def _expiry(days: int | None) -> datetime | None:
    if days is None:
        return None

    return datetime.now(timezone.utc) + timedelta(days=days)


def _usage_error(message: str) -> int:
    print(message, file=sys.stderr)

    return 1


#
# Commands
#


async def list_keys(asid: str, *, json_output: bool) -> int:
    async with authenticated_client() as client:
        keys = await client.keys.list(asid)

    print_result(keys, json_output=json_output)

    return 0


async def add_generated(
    asid: str,
    alg: Alg,
    out: str,
    *,
    label: str | None,
    expires_at: datetime | None,
    json_output: bool,
) -> int:
    async with authenticated_client() as client:
        key = AgentKey.generate(alg)

        # The private key is written first, so a key the registry accepted can never be lost to
        # a failed write. If the registry refuses, the file is removed again; if the outcome is
        # unknown (network failure), it is kept.
        key.to_file(out)

        try:
            added = await client.keys.add(asid, key.public_jwk, expires_at=expires_at, label=label)
        except BaseException as err:
            settle_new_key_file(out, asid, err)

            raise

    print_result(added, json_output=json_output)

    if not json_output:
        print(f"\nPrivate key written to {out}. It is not stored anywhere else: keep it safe.")

    return 0


async def add_public(
    asid: str,
    path: str,
    *,
    label: str | None,
    expires_at: datetime | None,
    json_output: bool,
) -> int:
    public_jwk = _read_public_key(path)

    async with authenticated_client() as client:
        added = await client.keys.add(asid, public_jwk, expires_at=expires_at, label=label)

    print_result(added, json_output=json_output)

    return 0


async def revoke(asid: str, kid: str, reason: str | None, yes: bool, *, json_output: bool) -> int:
    async with authenticated_client() as client:
        if not yes:
            keys = await client.keys.list(asid)
            active = [key for key in keys if key.status == "active"]
            target_is_active = any(key.kid == kid for key in active)

            # Revoking the only active key leaves the AI agent unable to get a token.
            if (
                target_is_active
                and len(active) == 1
                and not confirm(
                    f"{kid} is the only active key of {asid}. Revoke it? The AI agent can't "
                    "authenticate until you add another key."
                )
            ):
                print("Cancelled.")

                return 1

        revoked = await client.keys.revoke(asid, kid, reason=reason)

    print_result(revoked, json_output=json_output)

    return 0


async def rotate(asid: str, alg: Alg, out: str, *, label: str | None, json_output: bool) -> int:
    """
    Add a new key, prove it can get a token, then revoke the old one. The registry allows two
    active keys, so the AI agent keeps working throughout.
    """
    credentials = await Session().current()

    async with authenticated_client() as client:
        # Neither request needs the other's result, so they wait on the network together.
        agent, keys = await asyncio.gather(client.agents.get(asid), client.keys.list(asid))

        if agent.status != "active":
            raise GetaiError(f"{asid} is {agent.status}: only an active AI agent can rotate keys")

        active = [key for key in keys if key.status == "active"]

        if not active:
            raise GetaiError(f"{asid} has no active key to rotate. Add one with `getai keys add`.")

        if len(active) > 1:
            raise GetaiError(
                f"{asid} already has two active keys, the most it can hold. Revoke one with "
                "`getai keys revoke` first, then rotate."
            )

        old = active[0]
        new_key = AgentKey.generate(alg)

        # Written before the registry hears of it: a registered key whose private half was
        # lost to a failed write would be unusable. Removed again if the registry refuses it.
        new_key.to_file(out)

        try:
            added = await client.keys.add(asid, new_key.public_jwk, label=label)
        except BaseException as err:
            settle_new_key_file(out, asid, err)

            raise

        # From here the new key is registered, so the file stays whatever happens next.
        identity = AgentIdentity(
            asid, new_key, dpop=agent.require_dpop, base_url=credentials.oauth_url
        )

        try:
            await identity.atoken()
        except GetaiError as err:
            raise GetaiError(
                f"The new key {added.kid} was added and saved to {out}, but it couldn't get a "
                f"token ({err}). The old key {old.kid} is still active and nothing was revoked. "
                "Fix the cause, then revoke one of the two keys."
            ) from None

        try:
            revoked = await client.keys.revoke(asid, old.kid, reason="rotated")
        except GetaiError as err:
            raise GetaiError(
                f"The new key {added.kid} works and is saved to {out}, but revoking the old key "
                f"{old.kid} failed ({err}). Both keys are active: run "
                f"`getai keys revoke {asid} {old.kid}`."
            ) from None

    if json_output:
        print_result({"new_key": added, "revoked_key": revoked}, json_output=True)

        return 0

    print_result(added)
    print(f"\nRevoked the old key {revoked.kid}.")
    print(f"Private key written to {out}. It is not stored anywhere else: keep it safe.")

    return 0


#
# Reading a public key file
#


def _read_public_key(path: str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        reason = err.strerror if isinstance(err, OSError) else "not a text file"

        raise InvalidInputError(
            f"Can't read the public key file {os.fspath(path)}: {reason}", field="public_key"
        ) from None

    if "PRIVATE KEY" in text:
        raise InvalidInputError(
            "That file holds a private key. Pass the public key only.", field="public_key"
        )

    if text.lstrip().startswith("{"):
        return _parse_jwk(text)

    return _jwk_from_pem(text)


def _parse_jwk(text: str) -> dict[str, Any]:
    try:
        jwk = json.loads(text)
    except ValueError:
        raise InvalidInputError(
            "The public key file isn't valid JSON", field="public_key"
        ) from None

    if not isinstance(jwk, dict):
        raise InvalidInputError("The public key file must hold one JWK object", field="public_key")

    return jwk


def _jwk_from_pem(text: str) -> dict[str, Any]:
    try:
        public_key = serialization.load_pem_public_key(text.encode())
    except (ValueError, TypeError):
        raise GetaiError(
            "The public key file is neither a JWK (JSON) nor a PEM public key"
        ) from None

    if isinstance(public_key, (ed25519.Ed25519PublicKey, ec.EllipticCurvePublicKey)):
        return jwk_from_public_key(public_key)

    raise InvalidInputError("The key must be Ed25519 or EC P-256", field="public_key")
