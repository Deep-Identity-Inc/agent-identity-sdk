"""Offline checks for the public ASID lookup (the proof API is mocked)."""

import asyncio

import httpx
import pytest
import respx

from getai_sdk import async_lookup, lookup

PROOF = "https://proof.example"

RECORD = {
    "asid": "ASID-AGT-TEST",
    "kind": "key",
    "status": "active",
    "status_changed_at": None,
    "verified": True,
    "verified_at": "2026-01-01T00:00:00Z",
    "created_at": "2026-01-01T00:00:00Z",
    "name": "test",
    "keys": [],
}


@pytest.fixture(autouse=True)
def proof_api(monkeypatch):
    monkeypatch.setenv("GETAI_PROOF_API", PROOF)


@respx.mock
def test_lookup_finds_a_record():
    route = respx.get(f"{PROOF}/v1/agent/ASID-AGT-TEST").mock(
        return_value=httpx.Response(200, json=RECORD)
    )

    record = lookup("ASID-AGT-TEST")

    assert route.called
    assert record is not None and record.asid == "ASID-AGT-TEST"


@respx.mock
def test_lookup_returns_none_for_an_unknown_asid():
    respx.get(f"{PROOF}/v1/agent/ASID-AGT-NONE").mock(return_value=httpx.Response(404, json={}))

    assert lookup("ASID-AGT-NONE") is None


@respx.mock
def test_an_asid_can_not_change_the_route():
    route = respx.get(url__regex=rf"{PROOF}/v1/agent/.*").mock(
        return_value=httpx.Response(404, json={})
    )

    lookup("x?y=1#z")

    assert route.calls.last.request.url.raw_path == b"/v1/agent/x%3Fy%3D1%23z"


@respx.mock
def test_async_lookup_works_across_event_loops():
    respx.get(f"{PROOF}/v1/agent/ASID-AGT-TEST").mock(return_value=httpx.Response(200, json=RECORD))

    for _ in range(2):
        record = asyncio.run(async_lookup("ASID-AGT-TEST"))

        assert record is not None
