# deepidv Agent Identity SDK for Python

[![CI](https://github.com/Deep-Identity-Inc/agent-identity-sdk/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Deep-Identity-Inc/agent-identity-sdk/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/getai-sdk)](https://pypi.org/project/getai-sdk/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/LICENSE)

The Python SDK and `getai` command line tool for [getai.id](https://getai.id), deepidv's identity layer for AI agents.

- **Library** (`import getai_sdk`): register AI agents, manage their keys, let an agent authenticate as itself while it runs, sign the requests it sends to other tools, and check any AI agent by its ASID.
- **CLI** (`getai`): the same management operations from a terminal.

|              |                                      |
| ------------ | ------------------------------------ |
| Package name | `getai-sdk` (what you `pip install`) |
| Import name  | `getai_sdk`                          |
| Command      | `getai`                              |
| Python       | 3.10 to 3.13                         |
| License      | [MIT](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/LICENSE)                       |

## What it is for

**Who it is for**

- **Operators:** companies that run AI agents and need to register them, hold their keys, and revoke or suspend them.
- **AI agents:** the running software. It signs in with its own private key and never holds the organization's API key.
- **Tool providers and merchants:** services that receive requests from AI agents and want to know which agent sent them and whether it is still in good standing.

**What it solves.** An AI agent has no identity of its own on the internet. Anything it sends could be made by anyone. The SDK gives each AI agent an identifier (an ASID) tied to a key only the agent holds, so the agent can prove who it is, an operator can control it, and anyone receiving its requests can verify them.

**Why use it**

- The private key stays with the AI agent. Only the public key is ever sent to getai, and the SDK refuses to send anything that carries private key material.
- Short-lived access tokens, with DPoP proofs so a stolen token is of no use to anyone else.
- Keys rotate without downtime: an AI agent can hold two active keys at once.
- A tool provider can check an AI agent with a public lookup, with no account and no credentials.
- Signed requests (`X-UAIIP-Attestation`) bind each call to its method, URL, time and body, so they can't be replayed against another endpoint or altered in transit.
- Sync and async clients, typed models, and one error hierarchy.

The same identity is what getai.id Agent Pay builds on: an AI agent that authenticates with `AgentIdentity` can use getai's MCP tools, including the ones that check an agent-initiated purchase against a mandate that a verified person signed.

## Concepts

| Term                     | Meaning                                                                                                                                                                                                                            |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **AI agent**             | The software that acts on someone's behalf. Registered by an operator.                                                                                                                                                             |
| **Operator**             | The organization that registers and manages AI agents.                                                                                                                                                                             |
| **ASID**                 | The AI agent's identifier, for example `ASID-AGT-3F9A1C0B7E42`. Public.                                                                                                                                                            |
| **Organization API key** | The operator's credential for managing AI agents (`GETAI_API_KEY`). Never given to an AI agent.                                                                                                                                    |
| **Key**                  | An Ed25519 (`EdDSA`) or EC P-256 (`ES256`) key pair. The private half belongs to the AI agent. The public half is registered with getai. Keys expire after 90 days by default, and an AI agent can hold two active keys at a time. |
| **VOC**                  | The operator's own identity verification (KYC). An organization must have completed it before it can register AI agents.                                                                                                           |
| **Access token**         | A short-lived credential an AI agent gets by proving it holds its private key. It is used to call getai's MCP endpoint.                                                                                                            |
| **DPoP**                 | A proof, signed with the AI agent's key for each request, that ties an access token to its holder. On by default.                                                                                                                  |
| **Attestation**          | The `X-UAIIP-Attestation` header: a signature by the AI agent over one request, sent to a tool provider, who checks it against the public lookup.                                                                                  |
| **MCP**                  | Model Context Protocol. getai.id offers an MCP endpoint that an authenticated AI agent connects to.                                                                                                                                |

## Install

```bash
pip install getai-sdk            # library and CLI
pip install "getai-sdk[mcp]"     # adds AgentIdentity.mcp_session()
```

Python 3.10 or newer. The `mcp` extra works with MCP Python SDK 1.x and 2.x. Without it everything works except `mcp_session()`, which raises an `ImportError` that names the extra.

## Who uses what

| You are...                                    | Use                                 | Credential                           |
| --------------------------------------------- | ----------------------------------- | ------------------------------------ |
| An operator managing AI agents from code      | `GetaiClient` / `AsyncGetaiClient`  | Organization API key                 |
| An operator managing AI agents by hand        | the `getai` CLI                     | `getai login` (your deepidv account) |
| An AI agent running in production             | `AgentIdentity`                     | The AI agent's own private key only  |
| A tool provider or merchant checking an agent | `lookup()` / `verify_attestation()` | None                                 |

## Configuration

| Variable             | Used by                            | Meaning                                                                                   |
| -------------------- | ---------------------------------- | ----------------------------------------------------------------------------------------- |
| `GETAI_API_KEY`      | `GetaiClient`, `AsyncGetaiClient`  | The organization API key, if you don't pass `api_key=`.                                   |
| `GETAI_PRIVATE_KEY`  | `AgentKey.from_env()`              | The AI agent's private key as PEM text. You can name another variable.                    |
| `GETAI_BASE_URL`     | clients, `getai login`             | The management API, if you don't pass `base_url=`. Default: `https://api.deepidv.com/v1`. |
| `GETAI_MCP_BASE_URL` | `AgentIdentity`, `getai login`     | The MCP and OAuth host. Default: `https://mcp.deepidv.com`.                               |
| `GETAI_PROOF_API`    | `lookup()`, `verify_attestation()` | The public lookup service. Default: `https://api.proof.deepidv.com`.                      |

The defaults are production. To work against a development or staging environment, set the three URL variables to that environment's hosts. An explicit argument always wins over a variable.

## Quickstart

### 1. An operator registers an AI agent and a key

```python
from getai_sdk import AgentKey, GetaiClient, VocRequiredError

client = GetaiClient()  # reads GETAI_API_KEY, or GetaiClient(api_key="...")

try:
    agent = client.agents.register(
        name="invoice-bot",
        description="Pays supplier invoices",
        self_asserted={"vendor": "Acme", "model": "claude-sonnet-5-5"},
    )
except VocRequiredError as err:
    # The organization hasn't completed its verification (VOC) yet.
    print(err.reason)  # "no_admin_user", "no_verification_session" or "no_passing_session"
    raise

# The private key stays on your side. Only the public key is sent.
key = AgentKey.generate()  # EdDSA by default, or AgentKey.generate("ES256")
key.to_file("invoice-bot.pem")  # mode 0600; refuses to overwrite an existing file

registered = client.keys.add(agent.asid, key.public_jwk, label="prod-2026-12")
print(registered.kid, registered.expires_at)
```

### 2. The AI agent authenticates as itself

```python
import os

from getai_sdk import AgentIdentity, AgentKey

identity = AgentIdentity(
    os.environ["GETAI_ASID"],
    AgentKey.from_env("GETAI_PRIVATE_KEY"),  # or AgentKey.from_file(path)
)

# An initialized mcp.ClientSession (needs the mcp extra)
async with identity.mcp_session() as session:
    tools = await session.list_tools()
```

### 3. A tool provider verifies a signed request

The AI agent adds the header to the requests it sends:

```python
import httpx

async with httpx.AsyncClient(auth=identity.attestation_auth()) as http:
    await http.post("https://tool.example/api", json={"amount": 1000})
```

The tool provider checks it:

```python
from getai_sdk import AttestationError, verify_attestation

used: set[str] = set()  # use a store shared by all your servers (Redis, a database) in production


def already_used(jti: str) -> bool:
    if jti in used:
        return True

    used.add(jti)

    return False


try:
    record = verify_attestation(
        request.headers["X-UAIIP-Attestation"],
        method=request.method,
        url=public_url,  # the URL the caller used, not one your proxy rewrote
        body=body,       # the exact bytes of the body
        seen=already_used,
    )
except AttestationError as err:
    print(err.reason)  # for example "bad_signature", "stale", "not_active", "replayed"
else:
    print(record.asid, record.name, record.verified)
```

## API overview

### Clients: `GetaiClient`, `AsyncGetaiClient`

`AsyncGetaiClient` has the same methods, awaited. Both are context managers (`with` / `async with`) that close their connections.

| Call                                                          | What it does                                                                             |
| ------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `client.agents.register(name, *, description, self_asserted)` | Register an AI agent. Safe to retry: the SDK sends an idempotency key.                   |
| `client.agents.get(asid)`                                     | One AI agent.                                                                            |
| `client.agents.list(*, status, limit)`                        | Your AI agents. Iterating follows the pages for you. `limit` is the page size (1 to 50). |
| `client.agents.suspend(asid, *, reason)` / `resume(asid)`     | Pause and unpause an AI agent.                                                           |
| `client.agents.revoke(asid, *, reason)`                       | Permanently revoke an AI agent and all its keys.                                         |
| `client.keys.add(asid, public_jwk, *, expires_at, label)`     | Register a public key. Expires after 90 days at most.                                    |
| `client.keys.list(asid)`                                      | An AI agent's keys.                                                                      |
| `client.keys.revoke(asid, kid, *, reason)`                    | Permanently revoke one key.                                                              |

Options: `GetaiClient(api_key=None, *, base_url=None, timeout=None, max_retries=None)`.

### `AgentKey`

| Call                                                            | What it does                                                   |
| --------------------------------------------------------------- | -------------------------------------------------------------- |
| `AgentKey.generate(alg="EdDSA")`                                | A new key. `alg` is `"EdDSA"` or `"ES256"`.                    |
| `AgentKey.from_file(path)` / `from_env(name)` / `from_pem(pem)` | Load an unencrypted PKCS#8 PEM private key.                    |
| `key.public_jwk`                                                | The public key, as a JWK. This is what you register.           |
| `key.to_file(path, *, overwrite=False)` / `key.to_pem()`        | Save the key. Files are written 0600, and replaced atomically. |
| `key.sign(data)`                                                | A JWS-ready signature.                                         |

### `AgentIdentity` (runs inside the AI agent)

`AgentIdentity(asid, key, *, dpop=True, base_url=None, resource_url=None, timeout=None)`

| Call                                           | What it does                                                                                                       |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `identity.token()` / `await identity.atoken()` | A current access token, renewed before it expires.                                                                 |
| `identity.mcp_session()`                       | An async context manager yielding an initialized `mcp.ClientSession`. Needs the `mcp` extra.                       |
| `identity.httpx_auth(library="httpx")`         | An `httpx.Auth` that signs calls to the MCP endpoint. Use `"httpx2"` for MCP Python SDK 2.x clients.               |
| `identity.attestation_auth(library="httpx")`   | An `httpx.Auth` that adds `X-UAIIP-Attestation` to every request, for any host. It never carries the access token. |
| `identity.attest(method, url, body=b"")`       | The header value for one request, for HTTP libraries other than httpx.                                             |

The access token and its proofs are only sent to the AI agent endpoint. Any other host is refused.

### Looking up and verifying (no credentials)

| Call                                                                            | What it does                                                                                                                                   |
| ------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `lookup(asid)` / `await async_lookup(asid)`                                     | The public `AgentRecord`, or `None` if the ASID doesn't exist. Accepts both kinds of ASID: `key` (operator-run) and `oauth_client` (personal). |
| `verify_attestation(header, *, method, url, body=b"", max_age=60.0, seen=None)` | The `AgentRecord` of the AI agent that signed the request, or an `AttestationError`. `async_verify_attestation` is the async version.          |

`AttestationError.reason` is one of `malformed`, `wrong_type`, `unknown_asid`, `not_active`, `wrong_target`, `body_mismatch`, `stale`, `no_usable_key`, `bad_signature` or `replayed`.

### Errors

Every error is a `GetaiError`:

```
GetaiError
├── TransportError           never got a usable response (network, timeout, bad body)
├── AttestationError         .reason
└── APIError                 the server answered with an error; .status, .code, .body
    ├── InvalidInputError    .field (also raised before any request is sent)
    ├── AuthenticationError
    ├── PermissionDeniedError
    │   ├── NotEntitledError
    │   ├── OperatorSuspendedError
    │   └── VocRequiredError .reason
    ├── NotFoundError
    ├── ConflictError
    └── RateLimitError       .retry_after
```

Messages never contain headers or request bodies, so credentials can't leak through a traceback.

### Models

`Agent`, `AgentPage`, `AgentStatus`, `SelfAsserted`, `Key`, `KeyList`, `AgentRecord`, `RecordKey` and `VocStatus` are frozen dataclasses. Timestamps are timezone-aware `datetime` values.

## Behavior worth knowing

- **Retries.** Failed calls are retried up to `max_retries` times (default 2) with backoff, on 429, 502, 503, 504 and network errors. `Retry-After` is honored, capped at 30 seconds. A `POST` is only retried when it carries an idempotency key, which the SDK sends for `register`. Redirects are never followed.
- **Timeouts.** 30 seconds by default. Set `timeout=` on the client or the identity.
- **Checks before any request.** Names, descriptions, labels, expiry and public keys are validated locally, so a bad input fails fast and a private key can never be sent.
- **Rotating a key without downtime.** An AI agent can hold two active keys. Add the new key, check that it can get a token, then revoke the old one. `getai keys rotate` does all of this.
- **Async.** Every client has an async twin. `AgentIdentity` has both `token()` and `atoken()`, and its auth objects work with sync and async httpx clients.

## Security notes

- **Private keys.** `AgentKey` never prints its key, and files are written with mode 0600. `to_file()` refuses to overwrite a key unless you pass `overwrite=True`, because replacing a key that was never backed up locks the AI agent out. `*.pem` is in this repository's `.gitignore`: add it to yours.
- **API key.** Give the organization API key to operator code only. An AI agent in production needs just its ASID and private key.
- **Verifying attestations.**
  - Pass the URL the caller used. Behind a proxy that changes the `Host` header, build it from the public host (`X-Forwarded-Host`). Percent-encoding doesn't matter, so `/a%20b` and `/a b` are the same path.
  - The query string is not part of what is signed, so a query is not protected against tampering. Don't carry authority in a query string on endpoints that rely on attestation.
  - Attestations are valid for 60 seconds by default (`max_age`), and each carries a single-use id. The verifier remembers nothing, so pass `seen=` to refuse a replay inside that window, and keep the ids in a store shared by all your servers.
- **Tokens never travel.** The access token is only sent to the AI agent endpoint, and `attestation_auth()` never carries it.
- **Report a vulnerability** privately: see [SECURITY.md](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/SECURITY.md).

## CLI

```bash
getai login                      # sign in with your deepidv account (opens your browser)
getai voc                        # is your organization's verification (VOC) satisfied?

getai agents register --name invoice-bot --key-out invoice-bot.pem
getai agents list [--status active] [--limit N]
getai agents show ASID
getai agents update ASID [--name NAME] [--require-dpop | --no-require-dpop]
getai agents suspend ASID [--reason ...]
getai agents resume ASID
getai agents revoke ASID [--reason ...] [--yes]

getai keys list ASID
getai keys add ASID --generate --out key.pem     # or --public-key PATH (a JWK or PEM file)
getai keys rotate ASID --out new-key.pem
getai keys revoke ASID KID [--reason ...] [--yes]

getai lookup ASID                # public, no login
getai logout
```

- **Login.** `getai login` opens your browser to sign in. The session lasts 30 days and is stored in `~/.config/getai/credentials.json` (`%APPDATA%\getai` on Windows), readable by you only. `getai logout` ends it on the server and deletes the file.
- **Keys.** `agents register` needs `--key-out PATH` (generate the first key and save the private key there) or `--no-key`. A private key is written once, with mode 0600, and isn't stored anywhere else. If the network fails while a key is being registered, the file is kept and the message tells you how to check.
- **Scripting.** The `agents` and `keys` commands take `--json`. Errors go to stderr, and every command exits 1 on failure. `getai voc` exits 0 when satisfied and 1 when not.
- **Confirmations.** Destructive commands (`agents revoke`, revoking the only active key) ask first. Without a terminal, pass `--yes`.
- **Other environments.** `GETAI_BASE_URL` and `GETAI_MCP_BASE_URL` (or `--base-url` and `--oauth-url` on `login`) point the CLI at another environment.

## Run it from source

```bash
git clone https://github.com/Deep-Identity-Inc/agent-identity-sdk.git
cd agent-identity-sdk
```

You need [uv](https://docs.astral.sh/uv/). It installs the right Python for you.

**The CLI**

```bash
uv sync
uv run getai --help
uv run getai login
```

**The SDK**

```bash
uv sync --all-extras      # includes the mcp extra and the test tools
uv run pytest             # the offline test suite
```

To use your checkout from another project: `uv add --editable /path/to/agent-identity-sdk`. See [CONTRIBUTING.md](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/CONTRIBUTING.md) for the full development setup.

## Compatibility

- **Python:** 3.10, 3.11, 3.12 and 3.13.
- **MCP Python SDK:** 1.24 and later, including 2.x (`pip install "getai-sdk[mcp]"`). MCP 2.x itself needs Python 3.11 or newer.
- **Platforms:** tested on Linux in CI. macOS and Windows are expected to work but aren't tested automatically.

## Not in this version

Starting a verification from the CLI (`getai verify`) and keychain storage for the login token are not part of version 1. Personal AI agent connections stay with the browser OAuth flow.

## Links

- [getai.id](https://getai.id)
- [PyPI](https://pypi.org/project/getai-sdk/) · [Releases](https://github.com/Deep-Identity-Inc/agent-identity-sdk/releases) · [Latest release notes](https://github.com/Deep-Identity-Inc/agent-identity-sdk/releases/latest)
- [Changelog](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/CHANGELOG.md) · [Contributing](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/CONTRIBUTING.md) · [Security policy](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/SECURITY.md)
- [Report an issue](https://github.com/Deep-Identity-Inc/agent-identity-sdk/issues)

Released under the [MIT License](https://github.com/Deep-Identity-Inc/agent-identity-sdk/blob/master/LICENSE).
