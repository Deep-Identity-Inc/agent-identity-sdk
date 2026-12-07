"""Regression checks for the smaller findings of the pre-release review."""

import asyncio
import importlib
import sys
import threading

import httpx
import pytest
import respx

import getai_sdk
from getai_sdk import (
    AgentIdentity,
    AgentKey,
    GetaiClient,
    GetaiError,
    TransportError,
)
from getai_sdk._models._dates import parse_json_iso_date
from getai_sdk._models.lookup import AgentRecord, RecordKey
from getai_sdk.internal._http import ApiKeyAuth, HttpClient

BASE = "https://api.example/v1"

RECORD = {
    "asid": "A",
    "kind": "key",
    "status": "active",
    "status_changed_at": None,
    "verified": True,
    "verified_at": None,
    "created_at": "2026-01-01T00:00:00Z",
    "keys": [
        {
            "kid": "k",
            "alg": "EdDSA",
            "jwk": {"kty": "OKP"},
            "status": "active",
            "expires_at": "2027-01-01T00:00:00Z",
        }
    ],
}


def test_the_version_survives_missing_package_metadata(monkeypatch):
    from importlib import metadata

    def missing(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)

    try:
        reloaded = importlib.reload(getai_sdk)

        assert reloaded.__version__ == "0+unknown"
    finally:
        monkeypatch.undo()
        importlib.reload(getai_sdk)


@pytest.mark.parametrize(
    "text",
    ["2026-01-01T00:00:00.1Z", "2026-01-01T00:00:00.12345Z", "2026-01-01T00:00:00.123456789Z"],
)
def test_any_number_of_fraction_digits_parses_on_every_python(text):
    parsed = parse_json_iso_date(text)

    assert parsed is not None and parsed.second == 0 and parsed.microsecond > 0


@pytest.mark.parametrize(
    "change",
    [
        {"verified": "yes"},
        {"asid": 5},
        {"keys": "nope"},
        {"name": 5},
        {"require_dpop": "yes"},
        {"self_asserted": {"vendor": 5}},
        {"self_asserted": "x"},
        {"product": 5},
    ],
)
def test_a_lookup_record_with_wrong_types_is_refused(change):
    with pytest.raises(TypeError):
        AgentRecord.from_dict(RECORD | change)


def test_a_lookup_record_key_with_wrong_types_is_refused():
    good = RECORD["keys"][0]

    assert RecordKey.from_dict(good).kid == "k"

    for change in ({"jwk": "x"}, {"kid": 5}, {"status": None}):
        with pytest.raises(TypeError):
            RecordKey.from_dict(good | change)  # type: ignore[arg-type]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "30"])
def test_a_bad_timeout_is_refused(timeout):
    with pytest.raises(GetaiError):
        HttpClient(auth=None, base_url=BASE, timeout=timeout)


@pytest.mark.parametrize(
    "base",
    ["https://api.example/v1?x=1", "https://api.example/v1#f", "https://user:pw@api.example/v1"],
)
def test_a_base_url_with_a_query_fragment_or_credentials_is_refused(base):
    with pytest.raises(GetaiError):
        HttpClient(auth=None, base_url=base)


@respx.mock
@pytest.mark.parametrize("error", [httpx.DecodingError("x"), httpx.TooManyRedirects("x")])
def test_other_httpx_failures_are_transport_errors_not_raw(error):
    respx.get(f"{BASE}/x").mock(side_effect=error)

    with pytest.raises(TransportError):
        HttpClient(auth=ApiKeyAuth("k"), base_url=BASE, max_retries=0).get("/x")


@respx.mock
def test_a_longer_cursor_loop_is_detected():
    pages = iter(["a", "b", "a"])

    def page(request):
        cursor = next(pages)

        return httpx.Response(200, json={"items": [], "next_cursor": cursor})

    respx.get(f"{BASE}/getai-agents").mock(side_effect=page)

    with GetaiClient(api_key="k", base_url=BASE) as client, pytest.raises(TransportError):
        list(client.agents.list())


@respx.mock
def test_a_401_only_discards_the_token_that_was_refused():
    key = AgentKey.generate()
    identity = AgentIdentity("A", key, base_url="https://mcp.example")
    token_url = "https://mcp.example/v1/agent-mcp/oauth/token"
    respx.post(token_url).mock(
        return_value=httpx.Response(200, json={"access_token": "t1", "expires_in": 600})
    )

    identity.token()

    refused = identity._token
    assert refused is not None

    # Another caller already replaced the refused token with a newer one.
    identity._token = replacement = type(refused)(
        value="newer", refresh_at=refused.refresh_at, bound=refused.bound
    )
    identity._discard(refused)

    assert identity._token is replacement

    identity._discard(replacement)

    assert identity._token is None


def test_discard_can_run_while_other_threads_hold_tokens():
    identity = AgentIdentity("A", AgentKey.generate(), base_url="https://mcp.example")
    done = []

    thread = threading.Thread(target=lambda: done.append(identity._discard(None)))  # type: ignore[arg-type]
    thread.start()
    thread.join(2)

    assert done == [None]


def test_only_a_missing_mcp_package_gets_the_extra_hint(monkeypatch):
    from getai_sdk import _mcp

    identity = AgentIdentity("A", AgentKey.generate(), base_url="https://mcp.example")

    def fail_with(name):
        def fake_import(module, *args, **kwargs):
            if module.split(".")[0] == "mcp":
                raise ModuleNotFoundError(f"No module named {name!r}", name=name)

            return real(module, *args, **kwargs)

        return fake_import

    real = __import__

    async def attempt():
        async with _mcp.mcp_session(identity):
            pass

    monkeypatch.setattr("builtins.__import__", fail_with("mcp"))

    with pytest.raises(ImportError, match="getai-sdk\\[mcp\\]"):
        asyncio.run(attempt())

    monkeypatch.setattr("builtins.__import__", fail_with("some_other_dependency"))

    with pytest.raises(ModuleNotFoundError, match="some_other_dependency"):
        asyncio.run(attempt())


#
# Key files after a failed registration
#


def _settle(out, err):
    from getai_sdk.cli.commands._common import settle_new_key_file

    settle_new_key_file(str(out), "ASID-AGT-1", err)


def test_a_refused_registration_removes_the_private_key_file(tmp_path):
    from getai_sdk import ConflictError, InvalidInputError

    for err in (ConflictError("full", status=409), InvalidInputError("bad")):
        path = tmp_path / "k.pem"
        path.write_text("key")

        _settle(path, err)

        assert not path.exists()


def test_an_unknown_outcome_keeps_the_private_key_file_and_says_how_to_check(tmp_path):
    path = tmp_path / "k.pem"
    path.write_text("key")

    with pytest.raises(TransportError, match="may or may not be registered"):
        _settle(path, TransportError("timeout"))

    assert path.read_text() == "key"


@pytest.mark.parametrize("err", [KeyboardInterrupt(), asyncio.CancelledError()])
def test_an_interrupted_registration_keeps_the_private_key_file(tmp_path, err):
    path = tmp_path / "k.pem"
    path.write_text("key")

    _settle(path, err)

    assert path.exists()


#
# CLI
#


@respx.mock
def test_a_failing_lookup_is_a_clean_error_not_a_traceback(capsys, monkeypatch):
    monkeypatch.setenv("GETAI_PROOF_API", "https://proof.example")
    respx.get("https://proof.example/v1/agent/A").mock(side_effect=httpx.ConnectError("down"))
    monkeypatch.setattr(sys, "argv", ["getai", "lookup", "A"])

    from getai_sdk.cli import main

    assert main() == 1
    assert "failed" in capsys.readouterr().err


def test_login_errors_go_to_stderr(capsys, monkeypatch):
    from getai_sdk.cli import main
    from getai_sdk.cli.auth import login as login_module

    async def fail(*args, **kwargs):
        raise GetaiError("Login failed: nope")

    monkeypatch.setattr(login_module, "login", fail)
    monkeypatch.setattr(sys, "argv", ["getai", "login"])

    assert main() == 1

    captured = capsys.readouterr()

    assert "Login failed: nope" in captured.err and captured.out == ""
