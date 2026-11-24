"""
from getai_sdk import (
    AgentKey,  # an AI agent's key pair, held locally
    GetaiClient,  # management, using the organization API key
    VocRequiredError,  # subclass of GetaiError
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
"""
