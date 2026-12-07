# getai-sdk

[![CI](https://github.com/Deep-Identity-Inc/agent-identity-sdk/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Deep-Identity-Inc/agent-identity-sdk/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Python SDK and `getai` CLI for operators of AI agents on [getai.id](https://getai.id) Agent Pay.

- **Library** (`import getai_sdk`): register AI agents, manage their keys, let an agent authenticate as itself at runtime, and look up any ASID.
- **CLI** (`getai`): the same management operations from a terminal.

## Install

```bash
pip install getai-sdk            # library and CLI
pip install "getai-sdk[mcp]"     # adds AgentIdentity.mcp_session()
```

Python 3.10 or newer. The `mcp` extra covers MCP Python SDK 1.x and 2.x. Without it, everything works except `mcp_session()`, which raises an `ImportError` that names the extra.

## Who uses what

| You are...                                     | Use                                                                 | Credential                          |
| ---------------------------------------------- | ------------------------------------------------------------------- | ----------------------------------- |
| An operator managing AI agents from code       | `GetaiClient` / `AsyncGetaiClient`                                  | Organization API key                |
| An operator managing AI agents by hand         | the `getai` CLI                                                     | `getai login` (your deepidv account) |
| An AI agent running in production              | `AgentIdentity`                                                     | The agent's own private key only    |
| A tool provider or merchant checking an agent  | `lookup()` / `async_lookup()`                                       | None                                |

An AI agent in production never holds the organization's API key.

## Quickstart (library)

```python
from getai_sdk import AgentKey, GetaiClient, VocRequiredError

client = GetaiClient()  # reads GETAI_API_KEY, or GetaiClient(api_key="...")

# Register an AI agent
try:
    agent = client.agents.register(
        name="invoice-bot",
        description="Pays supplier invoices",
        self_asserted={"vendor": "Acme", "model": "claude-sonnet-5-5"},
    )
except VocRequiredError as err:
    # The organization's accountable user hasn't completed verification (KYC).
    print(err.reason)  # "no_admin_user", "no_verification_session" or "no_passing_session"
    raise

# Give it a key. The private key stays on your side; only the public key is sent.
key = AgentKey.generate()  # EdDSA by default, or AgentKey.generate("ES256")
key.to_file("invoice-bot.pem")  # mode 0600; refuses to overwrite an existing file

registered = client.keys.add(agent.asid, key.public_jwk, label="prod-2026-12")
print(registered.kid, registered.expires_at)  # keys expire after 90 days by default

# Read and manage
agent = client.agents.get(agent.asid)

for item in client.agents.list(status="active"):  # pages through automatically
    print(item.asid, item.name, item.status)

client.keys.list(agent.asid)
client.keys.revoke(agent.asid, registered.kid, reason="rotated")
client.agents.suspend(agent.asid, reason="investigating")
client.agents.resume(agent.asid)
client.agents.revoke(agent.asid)  # permanent
```

`AsyncGetaiClient` has the same methods, awaited. Both clients can be used as context managers (`with` / `async with`) to close their connections.

Every error is a `GetaiError` (`from getai_sdk import GetaiError`), with subclasses such as `AuthenticationError`, `NotFoundError`, `RateLimitError` (`.retry_after`), `InvalidInputError` (`.field`) and `VocRequiredError` (`.reason`).

### Rotating a key without downtime

An AI agent can hold two active keys. Add the new key, check it works, then revoke the old one. The CLI does all of this in one command (`getai keys rotate`).

## An AI agent authenticating as itself

`AgentIdentity` is what runs inside the AI agent. It holds the ASID and the private key, gets short-lived access tokens, adds DPoP proofs, and refreshes the token before it expires. It is async only.

```python
import os

import httpx

from getai_sdk import AgentIdentity, AgentKey

identity = AgentIdentity(
    os.environ["GETAI_ASID"],
    AgentKey.from_env("GETAI_PRIVATE_KEY"),  # the PEM text; or AgentKey.from_file(path)
    dpop=True,  # the default; required when the AI agent has require_dpop
)

# Without a framework: an initialized mcp.ClientSession (needs the mcp extra)
async with identity.mcp_session() as session:
    tools = await session.list_tools()
    await session.call_tool("authorize_checkout", {...})

# With your own HTTP client or a framework's MCP client
async with httpx.AsyncClient(auth=identity.httpx_auth()) as http:
    ...
```

`httpx_auth()` returns an `httpx.Auth` and works with sync and async clients. MCP Python SDK 2.x uses `httpx2` instead; for a client from that library use `identity.httpx_auth("httpx2")`.

The token and its proofs are only ever sent to the AI agent endpoint. Any other host is refused.

## Checking an AI agent (no credentials)

```python
from getai_sdk import lookup

record = lookup("ASID-AGT-3F9A1C0B7E42")  # None if the ASID doesn't exist

if record and record.status == "active":
    print(record.name, record.verified, [k.kid for k in record.keys or []])
```

`async_lookup()` is the async version. It accepts both ASID kinds (`key` for operator-run agents and `oauth_client` for personal ones).

## Proving who an AI agent is to other tools (`X-UAIIP-Attestation`)

An AI agent signs each request it sends to someone else's tool with its own key. The signature covers the ASID, the time, the method and URL, and a hash of the body:

```python
async with httpx.AsyncClient(auth=identity.attestation_auth()) as http:
    await http.post("https://tool.example/api", json={...})   # adds X-UAIIP-Attestation

header = identity.attest("POST", url, body=b"...")           # for any other HTTP client
```

The tool provider checks it against the public lookup:

```python
from getai_sdk import AttestationError, verify_attestation

try:
    record = verify_attestation(
        request.headers["X-UAIIP-Attestation"], method=request.method, url=url, body=body
    )
except AttestationError as err:
    print(err.reason)     # for example "bad_signature", "stale", "not_active"
```

Pass the URL the caller used, not one your proxy rewrote: behind a proxy that changes the `Host` header, build it from the public host (`X-Forwarded-Host`). Percent-encoding does not matter: `/a%20b` and `/a b` are the same path.

`attestation_auth()` never carries the access token, so it is safe to use with any host. The verifier does not remember used attestations: pass `seen=` to refuse replays inside the 60-second window.

## CLI

```bash
getai login                      # sign in with your deepidv account
getai voc                        # is your organization's verification (VOC) satisfied?

getai agents register --name invoice-bot --key-out invoice-bot.pem
getai agents list [--status active]
getai agents show ASID
getai agents update ASID --name new-name [--require-dpop | --no-require-dpop]
getai agents suspend ASID [--reason ...]
getai agents resume ASID
getai agents revoke ASID

getai keys list ASID
getai keys add ASID --generate --out key.pem     # or --public-key PATH (a JWK or PEM file)
getai keys rotate ASID --out new-key.pem
getai keys revoke ASID KID [--reason ...]

getai lookup ASID                # public, no login
getai logout
```

- `agents register` needs `--key-out PATH` (generate the first key and save the private key there) or `--no-key`. The private key is written once, with mode 0600, and is not stored anywhere else.
- The `agents` and `keys` commands take `--json` for machine-readable output.
- Private key files are never committed: `*.pem` is in `.gitignore`.

## What isn't here

Starting a verification from the CLI (`getai verify`) and keychain storage for the login token are not part of version 1. Personal AI agent connections stay with the browser OAuth flow.

## Development Setup

### Prerequisites

- [uv](https://docs.astral.sh/uv/). Install it with `curl -LsSf https://astral.sh/uv/install.sh | sh`, or `brew install uv`.
- Python 3.10, the oldest version the SDK supports. You don't need to install it yourself: `.python-version` pins it, and uv downloads it on first use.

### Install

From the repository root:

```bash
uv sync --all-extras
```

This creates `.venv/` and installs into it:

- the core dependencies (`httpx`, `cryptography`);
- the optional `mcp` extra, which `AgentIdentity.mcp_session()` needs;
- the `dev` dependency group (`pytest`, `pytest-asyncio`, `respx`, `ruff`), which uv installs by default;
- the package itself, in editable mode, so changes under `src/` take effect without reinstalling.

Run everything through `uv run`, which uses `.venv` and the versions pinned in `uv.lock`. There's no need to activate the virtual environment.

```bash
uv run getai --help
```

### Working with the optional `mcp` extra

Users install the extra with `pip install "getai-sdk[mcp]"`. Only `src/getai_sdk/_mcp.py` may import `mcp`, and only when `mcp_session()` is called. Everything else must work without it.

| Goal                                        | Command                                                                                   |
| ------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Install with the extra (normal development) | `uv sync --all-extras` (or `uv sync --extra mcp`)                                         |
| Check the core works **without** `mcp`      | `uv sync`, then `uv run pytest`                                                           |
| Test against mcp 1.x                        | `uv sync --extra mcp`, then `uv pip install "mcp>=1.24,<2"` and `uv run --no-sync pytest` |
| Test against mcp 2.x                        | `uv sync --extra mcp`, then `uv run pytest` (the lockfile resolves the latest 2.x)        |

`uv sync` without `--extra` removes `mcp` from `.venv`, which is how you check the core never imports it. Run `uv sync --all-extras` afterwards to get it back. `--no-sync` stops `uv run` from reinstalling the locked mcp 2.x over the 1.x you just installed.

### Tests

```bash
uv run pytest
```

### Formatting and linting (ruff)

Ruff is both the formatter and the linter. Its configuration is in `pyproject.toml` under `[tool.ruff]`: lines up to 100 characters, double quotes, and the rule sets `E`, `W`, `F`, `I`, `UP`, `B`, `SIM` and `RUF`.

| Task                                         | Command                      |
| -------------------------------------------- | ---------------------------- |
| Format the code                              | `uv run ruff format`         |
| Check formatting without changing files (CI) | `uv run ruff format --check` |
| Lint                                         | `uv run ruff check`          |
| Lint and apply safe fixes                    | `uv run ruff check --fix`    |

Notes:

- **Import sorting is a lint rule, not formatting.** `ruff format` doesn't reorder imports; `ruff check --fix` does, through the `I` rules. Run both before committing:

  ```bash
  uv run ruff check --fix && uv run ruff format
  ```

- `UP` rewrites code to the newest syntax Python 3.10 supports. Ruff reads the minimum version from `requires-python`, so don't set `target-version` separately.
- To skip one rule on one line, add `# noqa: <code>`, for example `# noqa: B008`. Use it sparingly and only with a reason.
- **Editor:** install the Ruff extension (VS Code: `charliermarsh.ruff`) and turn on format on save. It uses the same `pyproject.toml` settings.

### Dependencies

| Change                      | Command                           |
| --------------------------- | --------------------------------- |
| Add a runtime dependency    | `uv add <package>`                |
| Add to the `mcp` extra      | `uv add --optional mcp <package>` |
| Add a dev-only tool         | `uv add --dev <package>`          |
| Upgrade the locked versions | `uv lock --upgrade`               |

Commit `uv.lock` together with any change to `pyproject.toml`.

### Build

```bash
uv build
```

Writes the wheel and source distribution to `dist/`. You don't need to build before `uv run`; it's only for publishing.

### External drives

If the repository is on a different disk from uv's cache (for example an external SSD), uv warns that it can't hardlink and falls back to copying. The warning is harmless. To silence it on your machine, add this to `~/.config/uv/uv.toml`:

```toml
link-mode = "copy"
```
