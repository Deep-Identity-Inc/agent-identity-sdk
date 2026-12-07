"""
A smoke test against a real getai environment: register, add a key, look it up, sign a
request and verify it, then revoke. Never run by default and never on pull requests.

    GETAI_LIVE_TESTS=1 GETAI_API_KEY=... GETAI_BASE_URL=... GETAI_PROOF_API=... \
        pytest -m live tests/live

Point ``GETAI_BASE_URL`` and ``GETAI_PROOF_API`` at the environment the key belongs to (dev or
staging). The test registers one AI agent and revokes it at the end, even when it fails.
"""

import os
import uuid

import pytest

from getai_sdk import AgentIdentity, AgentKey, GetaiClient, lookup, verify_attestation

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("GETAI_LIVE_TESTS") != "1" or not os.environ.get("GETAI_API_KEY"),
        reason="set GETAI_LIVE_TESTS=1 and GETAI_API_KEY to run against a real environment",
    ),
]


def test_register_sign_verify_and_revoke():
    key = AgentKey.generate("EdDSA")
    url = "https://tool.example/api/run"
    body = b'{"hello": "world"}'

    with GetaiClient() as client:
        agent = client.agents.register(f"sdk-smoke-{uuid.uuid4().hex[:8]}")

        try:
            client.keys.add(agent.asid, key.public_jwk)

            record = lookup(agent.asid)

            assert record is not None and record.status == "active"

            identity = AgentIdentity(agent.asid, key)
            header = identity.attest("POST", url, body)

            verified = verify_attestation(header, method="POST", url=url, body=body)

            assert verified.asid == agent.asid
        finally:
            client.agents.revoke(agent.asid, reason="smoke test cleanup")
