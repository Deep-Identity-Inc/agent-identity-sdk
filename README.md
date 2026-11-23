# getai Agent Identity SDK

The getai agent identity SDK is an installable package that provides the following:

- A library that operators can import and use in their own AI agent's code
- A CLI tool for running getai same operations from a terminal i.e `getai register`, `getai keys add`

## What the library covers

Operations for organizations running their own AI agents:

- Register: register an AI agent. If the organization’s VOC isn’t satisfied, print the verification link.
- Keys: generate a key pair locally, upload the public JWK, list keys, rotate and revoke.
- Status: show the AI agent’s status and its VOC state.
- Attest: sign the X-UAIIP-Attestation header on outgoing requests. This waits until the open questions in the gap doc are settled.

Verification: an exact-ASID lookup that accepts either an operator (key) or personal (oauth_client) which a tool provider or merchant can use to check an AI agent.

## Not included in the library

- Personal-connection operations; those stay with the browser OAuth flow.
- World ID, fingerprinting and the soulbound token.

## Example Usage Code

```python
import os

from getai_sdk import (
    GetaiClient,      # management, using the organization API key
    AgentKey,         # an AI agent's key pair, held locally
    AgentIdentity,    # runtime: the AI agent authenticating as itself
    lookup,           # public ASID lookup, no credentials
    GetaiError,       # base class for every error the SDK raises
    VocRequiredError, # subclass of GetaiError
)

client = GetaiClient()  # reads GETAI_API_KEY; or GetaiClient(api_key="...")

# Register: no prefix; the registry uses AGT
try:
    agent = client.agents.register(
        name="invoice-bot",
        description="Pays supplier invoices",
        self_asserted={"vendor": "Acme", "model": "claude-sonnet-5-5"},
    )
except VocRequiredError as err:
    print(err.reason)  # "no_passing_session", etc. Finish verification in the CLI or Back Office.
    raise

print(agent.asid, agent.status)  # ASID-AGT-3f9a1c0b7e42 active

# Give it a key: the private key never leaves this machine
key = AgentKey.generate(alg="EdDSA")  # or "ES256"
registered = client.keys.add(agent.asid, key.public_jwk, label="prod-2026-11")
print(registered.kid, registered.expires_at)  # 90 days from now by default

# Read
agent = client.agents.get(agent.asid)
for a in client.agents.list():  # pages through automatically
    print(a.asid, a.name, a.status)

keys = client.keys.list(agent.asid)
client.keys.revoke(agent.asid, kid="...", reason="rotated")

voc = client.operator.voc()  # read-only: satisfied, reason, checked_at
```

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
