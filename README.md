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
