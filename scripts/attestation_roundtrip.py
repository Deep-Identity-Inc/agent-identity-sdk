"""
Signs a request with a registered AI agent's key and verifies it against the live public lookup.

    uv run python scripts/attestation_roundtrip.py ASID PRIVATE_KEY.pem \
        [--proof-api https://staging-api.proof.deepidv.com]

Needs an AI agent of kind ``key`` whose key is active. No login or API key: only its own key.
Exits 0 when the signed request verifies and every tampered one is refused.
"""

from __future__ import annotations

import argparse
import sys

import httpx

import getai_sdk._lookup as lookup_module
from getai_sdk import AgentIdentity, AgentKey, AttestationError, verify_attestation

URL = "https://tool.example/api/run"
BODY = b'{"amount": 10}'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("asid")
    parser.add_argument("key_file")
    parser.add_argument("--proof-api", default=lookup_module.PUBLIC_PROOF_API)
    args = parser.parse_args()

    lookup_module.PUBLIC_PROOF_API = args.proof_api
    lookup_module._http_client.cache_clear()

    identity = AgentIdentity(args.asid, AgentKey.from_file(args.key_file))
    failures = 0

    def check(name: str, expect: str | None, **overrides) -> None:
        nonlocal failures

        request = {"method": "POST", "url": URL, "body": BODY} | overrides
        header = identity.attest("POST", URL, BODY)

        try:
            record = verify_attestation(header, **request)
            outcome = None
            detail = f"{record.status}, verified={record.verified}"
        except AttestationError as err:
            outcome = err.reason
            detail = str(err)

        ok = outcome == expect
        failures += not ok

        print(f"{'ok  ' if ok else 'FAIL'} {name}: {outcome or 'verified'} ({detail})")

    check("signed request verifies", None)
    check("different body", "body_mismatch", body=b'{"amount": 99}')
    check("different URL", "wrong_target", url="https://other.example/api/run")
    check("different method", "wrong_target", method="GET")

    # The same thing through a real httpx client, as an operator would use it.
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)

        return httpx.Response(200)

    with httpx.Client(
        transport=httpx.MockTransport(handler), auth=identity.attestation_auth()
    ) as http:
        http.post(URL, content=BODY)

    try:
        verify_attestation(
            seen[0].headers["X-UAIIP-Attestation"], method="POST", url=URL, body=BODY
        )
        print("ok   attestation_auth() request verifies")
    except AttestationError as err:
        failures += 1
        print(f"FAIL attestation_auth() request: {err.reason}")

    print("PASSED" if not failures else f"{failures} FAILED")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
