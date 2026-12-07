"""Commands: agents register|show|list|update|suspend|resume|revoke."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..._agent_key import ALGS, AgentKey, Alg
from ..._errors import GetaiError, InvalidInputError
from ..._models import AgentStatus
from ...internal._operation import validate_description, validate_name
from ..auth.client import authenticated_client
from ..output.printer import print_result
from ..output.prompts import confirm
from ..private_ops.agents import update_agent
from ._common import add_json_flag, execute, settle_new_key_file

MAX_PAGE_SIZE = 50
STATUSES = ("active", "suspended", "revoked")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add this module's subcommands to the parser."""
    parser = subparsers.add_parser("agents", help="Manage your AI agents")
    commands = parser.add_subparsers(dest="agents_command", required=True)

    register_parser = commands.add_parser(
        "register", help="Register an AI agent and create its first key"
    )
    register_parser.add_argument("--name", required=True, help="The AI agent's name (1 to 80)")
    register_parser.add_argument("--description", help="What it does (up to 500 characters)")

    key_choice = register_parser.add_mutually_exclusive_group()
    key_choice.add_argument(
        "--key-out", metavar="PATH", help="Generate the first key and write the private key here"
    )
    key_choice.add_argument(
        "--no-key", action="store_true", help="Register without a key (add one with `keys add`)"
    )

    register_parser.add_argument(
        "--alg", choices=ALGS, default="EdDSA", help="Algorithm of the key (default: %(default)s)"
    )
    add_json_flag(register_parser)
    register_parser.set_defaults(handler=run_register)

    show = commands.add_parser("show", help="Show one AI agent")
    show.add_argument("asid")
    add_json_flag(show)
    show.set_defaults(handler=run_show)

    listing = commands.add_parser("list", help="List your AI agents")
    listing.add_argument("--status", choices=STATUSES, help="Only AI agents with this status")
    listing.add_argument("--limit", type=_positive_int, help="Show at most this many")
    add_json_flag(listing)
    listing.set_defaults(handler=run_list)

    update = commands.add_parser("update", help="Change an AI agent's name or DPoP requirement")
    update.add_argument("asid")
    update.add_argument("--name", help="The new name (1 to 80 characters)")
    update.add_argument(
        "--require-dpop",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Require (or stop requiring) DPoP-bound tokens",
    )
    add_json_flag(update)
    update.set_defaults(handler=run_update)

    suspend = commands.add_parser("suspend", help="Suspend an AI agent (it can be resumed)")
    suspend.add_argument("asid")
    suspend.add_argument("--reason", help="Why (up to 500 characters)")
    add_json_flag(suspend)
    suspend.set_defaults(handler=run_suspend)

    resume = commands.add_parser("resume", help="Resume a suspended AI agent")
    resume.add_argument("asid")
    add_json_flag(resume)
    resume.set_defaults(handler=run_resume)

    revoke = commands.add_parser("revoke", help="Revoke an AI agent and all its keys (permanent)")
    revoke.add_argument("asid")
    revoke.add_argument("--reason", help="Why (up to 500 characters)")
    revoke.add_argument("--yes", action="store_true", help="Don't ask for confirmation")
    add_json_flag(revoke)
    revoke.set_defaults(handler=run_revoke)


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None

    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")

    return value


#
# Synchronous handler wrappers
#


def run_register(args: argparse.Namespace) -> int:
    if args.key_out is None and not args.no_key:
        print(
            "Choose where the private key goes with --key-out PATH, or pass --no-key to "
            "register without a key.",
            file=sys.stderr,
        )

        return 1

    if args.no_key and args.alg != "EdDSA":
        print("--alg only goes with --key-out", file=sys.stderr)

        return 1

    return execute(
        register_agent(
            args.name,
            args.description,
            args.key_out,
            args.alg,
            json_output=args.json_output,
        )
    )


def run_show(args: argparse.Namespace) -> int:
    return execute(show(args.asid, json_output=args.json_output))


def run_list(args: argparse.Namespace) -> int:
    return execute(list_agents(args.status, args.limit, json_output=args.json_output))


def run_update(args: argparse.Namespace) -> int:
    return execute(update(args.asid, args.name, args.require_dpop, json_output=args.json_output))


def run_suspend(args: argparse.Namespace) -> int:
    return execute(suspend(args.asid, args.reason, json_output=args.json_output))


def run_resume(args: argparse.Namespace) -> int:
    return execute(resume(args.asid, json_output=args.json_output))


def run_revoke(args: argparse.Namespace) -> int:
    return execute(revoke(args.asid, args.reason, args.yes, json_output=args.json_output))


#
# Commands
#


async def register_agent(
    name: str,
    description: str | None,
    key_out: str | None,
    alg: Alg,
    *,
    json_output: bool,
) -> int:
    # Checked first so bad input fails before any login or network call.
    name = validate_name(name)
    description = validate_description(description)

    if key_out is not None and Path(key_out).exists():
        raise InvalidInputError(f"{key_out} already exists. Pick another path.", field="key_out")

    async with authenticated_client() as client:
        agent = await client.agents.register(name, description=description)

        key = None

        if key_out is not None:
            key = await _add_first_key(client, agent.asid, key_out, alg)

            # The register response predates the key, so read the agent again for its count.
            agent = await client.agents.get(agent.asid)

    if json_output:
        print_result({"agent": agent, "key": key}, json_output=True)

        return 0

    print_result(agent)

    if key is not None:
        print()
        print_result(key)
        print(f"\nPrivate key written to {key_out}. It is not stored anywhere else: keep it safe.")
    else:
        print(f"\nNo key yet. Add one with `getai keys add {agent.asid} --generate --out PATH`.")

    return 0


async def _add_first_key(client, asid: str, out: str, alg: Alg):
    recovery = f"`getai keys add {asid} --generate --out PATH`"
    key = AgentKey.generate(alg)

    try:
        key.to_file(out)
    except GetaiError as err:
        raise GetaiError(
            f"{asid} was registered, but the key file couldn't be written ({err}). "
            f"Add a key with {recovery}."
        ) from None

    try:
        return await client.keys.add(asid, key.public_jwk)
    except BaseException as err:
        settle_new_key_file(out, asid, err)

        if isinstance(err, GetaiError):
            raise GetaiError(
                f"{asid} was registered, but adding its key failed ({err}). "
                f"Add a key with {recovery}."
            ) from None

        raise


async def show(asid: str, *, json_output: bool) -> int:
    async with authenticated_client() as client:
        agent = await client.agents.get(asid)

    print_result(agent, json_output=json_output)

    return 0


async def list_agents(status: AgentStatus | None, limit: int | None, *, json_output: bool) -> int:
    page_size = None if limit is None else min(limit, MAX_PAGE_SIZE)

    async with authenticated_client() as client:
        agents = []

        async for agent in client.agents.list(status=status, limit=page_size):
            agents.append(agent)

            if limit is not None and len(agents) >= limit:
                break

    print_result(agents, json_output=json_output)

    return 0


async def update(
    asid: str, name: str | None, require_dpop: bool | None, *, json_output: bool
) -> int:
    # Built first so a bad input fails before any login or network call.
    operation = update_agent(asid, name=name, require_dpop=require_dpop)

    async with authenticated_client() as client:
        agent = await client._http.run(operation)

    print_result(agent, json_output=json_output)

    return 0


async def suspend(asid: str, reason: str | None, *, json_output: bool) -> int:
    async with authenticated_client() as client:
        agent = await client.agents.suspend(asid, reason=reason)

    print_result(agent, json_output=json_output)

    return 0


async def resume(asid: str, *, json_output: bool) -> int:
    async with authenticated_client() as client:
        agent = await client.agents.resume(asid)

    print_result(agent, json_output=json_output)

    return 0


async def revoke(asid: str, reason: str | None, yes: bool, *, json_output: bool) -> int:
    if not yes and not confirm(
        f"Revoke {asid}? This is permanent: it can't be resumed and all its keys are revoked."
    ):
        print("Cancelled.")

        return 1

    async with authenticated_client() as client:
        agent = await client.agents.revoke(asid, reason=reason)

    print_result(agent, json_output=json_output)

    return 0
