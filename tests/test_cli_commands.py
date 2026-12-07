"""The ``getai`` commands end to end: argv in, output and exit code out (API mocked)."""

import json
import os
import stat
import sys
import time

import httpx
import pytest
import respx

from getai_sdk import AgentKey
from getai_sdk.cli import main
from getai_sdk.cli.auth import token_store
from getai_sdk.cli.auth.token_store import Credentials
from getai_sdk.cli.commands import agents as agents_module
from getai_sdk.cli.commands import build_parser
from getai_sdk.cli.commands import keys as keys_module

ORIGIN = "https://mcp.example"
API = f"{ORIGIN}/v1"
ASID = "ASID-AGT-1"

AGENT = {
    "asid": ASID,
    "name": "bot",
    "description": None,
    "status": "active",
    "require_dpop": True,
    "self_asserted": None,
    "active_key_count": 1,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
    "suspended_at": None,
    "revoked_at": None,
}


def _key(kid="k1", status="active", **changes):
    return {
        "kid": kid,
        "alg": "EdDSA",
        "status": status,
        "public_jwk": {"kty": "OKP", "crv": "Ed25519", "x": "abc"},
        "label": None,
        "expires_at": "2027-01-01T00:00:00Z",
        "revoked_at": None,
    } | changes


@pytest.fixture
def logged_in():
    now = int(time.time())

    token_store.save(
        Credentials(
            access_token="access-1",
            access_expires_at=now + 3600,
            refresh_token="refresh-1",
            session_expires_at=now + 86400,
            client_id="getai-cli",
            api_base_url=API,
            oauth_url=ORIGIN,
        )
    )


@pytest.fixture
def run(capsys, monkeypatch):
    def invoke(*argv: str) -> tuple[int, str, str]:
        monkeypatch.setattr(sys, "argv", ["getai", *argv])

        try:
            code = main()
        except SystemExit as exit_:
            code = int(exit_.code or 0)

        out, err = capsys.readouterr()

        return code, out, err

    return invoke


def _ok(body, status=200):
    return httpx.Response(status, json=body)


#
# Parser
#


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["nope"],
        ["agents"],
        ["agents", "list", "--limit", "0"],
        ["agents", "list", "--status", "weird"],
        ["keys", "add", ASID],
        ["keys", "add", ASID, "--generate", "--public-key", "x"],
        ["keys", "add", ASID, "--generate", "--expires-in-days", "91"],
        ["agents", "register", "--name", "x", "--key-out", "a", "--no-key"],
    ],
)
def test_bad_command_lines_are_usage_errors(argv):
    with pytest.raises(SystemExit) as err:
        build_parser().parse_args(argv)

    assert err.value.code == 2


def test_every_command_is_registered():
    parser = build_parser()

    for argv in (
        ["lookup", "A"],
        ["login"],
        ["logout"],
        ["voc"],
        ["agents", "show", "A"],
        ["keys", "list", "A"],
    ):
        assert parser.parse_args(argv).handler


#
# Not logged in
#


@pytest.mark.parametrize(
    "argv",
    [["voc"], ["agents", "list"], ["agents", "show", ASID], ["keys", "list", ASID]],
)
def test_commands_that_need_a_login_say_so(run, argv):
    code, out, err = run(*argv)

    assert code == 1 and "Not logged in" in (out + err)


#
# lookup, login, logout, voc
#

RECORD = {
    "asid": ASID,
    "kind": "key",
    "status": "active",
    "status_changed_at": None,
    "verified": True,
    "verified_at": "2026-01-01T00:00:00Z",
    "created_at": "2026-01-01T00:00:00Z",
    "keys": [],
}


@respx.mock
def test_lookup_prints_the_record_or_says_none_was_found(run, monkeypatch):
    monkeypatch.setenv("GETAI_PROOF_API", "https://proof.example")
    respx.get(f"https://proof.example/v1/agent/{ASID}").mock(return_value=_ok(RECORD))
    respx.get("https://proof.example/v1/agent/NONE").mock(return_value=_ok({}, 404))

    code, out, _ = run("lookup", ASID)

    assert code == 0 and ASID in out

    code, out, _ = run("lookup", "NONE")

    assert code == 1 and "No AI agent found" in out


def test_login_reports_who_logged_in_and_errors_exit_1(run, monkeypatch):
    from getai_sdk import GetaiError
    from getai_sdk.cli.auth import login as login_module

    async def ok(base_url, oauth_url, announce=print):
        assert base_url.startswith("https://") and oauth_url.startswith("https://")

        return login_module.LoginResult("ada", "admin", "org1", int(time.time()) + 86400)

    monkeypatch.setattr(login_module, "login", ok)

    code, out, _ = run("login")

    assert code == 0 and "Logged in as ada (admin) in organization org1" in out

    async def fail(*args, **kwargs):
        raise GetaiError("Login failed: nope")

    monkeypatch.setattr(login_module, "login", fail)

    code, _, err = run("login")

    assert code == 1 and "Login failed: nope" in err


def test_login_urls_follow_the_environment(monkeypatch):
    monkeypatch.setenv("GETAI_BASE_URL", "https://dev.example/v1")
    monkeypatch.setenv("GETAI_MCP_BASE_URL", "https://dev-mcp.example")

    args = build_parser().parse_args(["login"])

    assert args.base_url == "https://dev.example/v1"
    assert args.oauth_url == "https://dev-mcp.example"


def test_logout_says_what_happened(run, logged_in):
    with respx.mock:
        respx.post(f"{ORIGIN}/oauth/revoke").mock(return_value=httpx.Response(200))

        code, out, _ = run("logout")

    assert code == 0 and "Logged out" in out and token_store.load() is None

    code, out, _ = run("logout")

    assert code == 0 and "Not logged in" in out


def test_logout_warns_when_the_session_could_not_be_ended(run, logged_in):
    with respx.mock:
        respx.post(f"{ORIGIN}/oauth/revoke").mock(side_effect=httpx.ConnectError("x"))

        _, out, _ = run("logout")

    assert "Warning: could not end the session" in out and "Logged out" in out


@respx.mock
@pytest.mark.parametrize(
    "body, code, text",
    [
        (
            {"satisfied": True, "reason": None, "checked_at": "2026-01-01T10:00:00Z"},
            0,
            "VOC satisfied",
        ),
        (
            {"satisfied": False, "reason": "no_admin_user", "checked_at": None},
            1,
            "VOC not satisfied",
        ),
    ],
)
def test_voc_exit_code_tells_scripts_the_answer(run, logged_in, body, code, text):
    respx.get(f"{API}/getai-operator/voc").mock(return_value=_ok(body))

    got, out, _ = run("voc")

    assert got == code and text in out


@respx.mock
def test_a_voc_required_error_explains_what_to_do(run, logged_in):
    respx.get(f"{API}/getai-agents/{ASID}").mock(
        return_value=_ok({"code": "voc_required", "reason": "no_admin_user"}, 409)
    )

    code, _, err = run("agents", "show", ASID)

    assert code == 1 and "Reason: no_admin_user" in err and "Back Office" in err


#
# agents
#


@respx.mock
def test_show_prints_text_or_json(run, logged_in):
    respx.get(f"{API}/getai-agents/{ASID}").mock(return_value=_ok(AGENT))

    code, out, _ = run("agents", "show", ASID)

    assert code == 0 and "asid:" in out and "bot" in out

    code, out, _ = run("agents", "show", ASID, "--json")

    assert json.loads(out)["asid"] == ASID
    assert json.loads(out)["created_at"] == "2026-01-01T00:00:00+00:00"


@respx.mock
def test_list_prints_a_table_filters_and_stops_at_the_limit(run, logged_in):
    second = AGENT | {"asid": "ASID-AGT-2"}
    route = respx.get(f"{API}/getai-agents").mock(
        return_value=_ok({"items": [AGENT, second], "next_cursor": "more"})
    )

    code, out, _ = run("agents", "list", "--status", "active", "--limit", "1")

    assert code == 0 and "ASID-AGT-1" in out and "ASID-AGT-2" not in out
    assert route.call_count == 1
    assert route.calls.last.request.url.params["status"] == "active"
    assert route.calls.last.request.url.params["limit"] == "1"


@respx.mock
def test_list_caps_the_page_size_and_says_when_nothing_matches(run, logged_in):
    route = respx.get(f"{API}/getai-agents").mock(
        return_value=_ok({"items": [], "next_cursor": None})
    )

    code, out, _ = run("agents", "list", "--limit", "500")

    assert code == 0 and "Nothing found." in out
    assert route.calls.last.request.url.params["limit"] == "50"


@respx.mock
def test_register_with_a_key_writes_the_private_key_and_registers_the_public_one(
    run, logged_in, tmp_path
):
    out_path = tmp_path / "agent.pem"

    respx.post(f"{API}/getai-agents").mock(return_value=_ok(AGENT, 201))
    key_route = respx.post(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok(_key(), 201))
    respx.get(f"{API}/getai-agents/{ASID}").mock(return_value=_ok(AGENT))

    code, out, _ = run("agents", "register", "--name", "bot", "--key-out", str(out_path))

    sent = json.loads(key_route.calls.last.request.content)["public_jwk"]
    saved = AgentKey.from_file(out_path)

    assert code == 0 and "Private key written" in out
    assert saved.public_jwk == sent and "d" not in sent
    assert stat.S_IMODE(os.stat(out_path).st_mode) == 0o600
    assert "PRIVATE KEY" not in out


@respx.mock
def test_register_json_has_the_agent_and_the_key(run, logged_in, tmp_path):
    respx.post(f"{API}/getai-agents").mock(return_value=_ok(AGENT, 201))
    respx.post(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok(_key(), 201))
    respx.get(f"{API}/getai-agents/{ASID}").mock(return_value=_ok(AGENT))

    code, out, _ = run(
        "agents", "register", "--name", "bot", "--key-out", str(tmp_path / "k.pem"), "--json"
    )

    assert code == 0 and set(json.loads(out)) == {"agent", "key"}


@respx.mock
def test_register_without_a_key_points_at_how_to_add_one(run, logged_in):
    respx.post(f"{API}/getai-agents").mock(return_value=_ok(AGENT, 201))

    code, out, _ = run("agents", "register", "--name", "bot", "--no-key")

    assert code == 0 and "No key yet" in out


@respx.mock
def test_register_refuses_bad_input_before_any_request(run, logged_in, tmp_path):
    existing = tmp_path / "taken.pem"
    existing.write_text("x")

    for argv in (
        ["agents", "register", "--name", "bot"],
        ["agents", "register", "--name", "bot", "--no-key", "--alg", "ES256"],
        ["agents", "register", "--name", "", "--no-key"],
        ["agents", "register", "--name", "bot", "--key-out", str(existing)],
    ):
        code, _, err = run(*argv)

        assert code == 1 and err

    assert not respx.calls
    assert existing.read_text() == "x"


@respx.mock
def test_a_failed_key_registration_removes_the_private_key_file_and_says_how_to_recover(
    run, logged_in, tmp_path
):
    out_path = tmp_path / "agent.pem"

    respx.post(f"{API}/getai-agents").mock(return_value=_ok(AGENT, 201))
    respx.post(f"{API}/getai-agents/{ASID}/keys").mock(
        return_value=_ok({"code": "key_limit", "error": "too many"}, 409)
    )

    code, _, err = run("agents", "register", "--name", "bot", "--key-out", str(out_path))

    assert code == 1 and ASID in err and "keys add" in err
    assert not out_path.exists()


@respx.mock
def test_update_sends_only_what_was_given(run, logged_in):
    route = respx.patch(f"{API}/getai-agents/{ASID}").mock(return_value=_ok(AGENT))

    assert run("agents", "update", ASID, "--name", "new")[0] == 0
    assert json.loads(route.calls.last.request.content) == {"name": "new"}

    assert run("agents", "update", ASID, "--no-require-dpop")[0] == 0
    assert json.loads(route.calls.last.request.content) == {"require_dpop": False}


@respx.mock
def test_update_with_nothing_to_change_is_an_error_without_a_request(run, logged_in):
    code, _, err = run("agents", "update", ASID)

    assert code == 1 and "Nothing to update" in err
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    "argv, path, body",
    [
        (["suspend", ASID, "--reason", "why"], "suspend", {"reason": "why"}),
        (["resume", ASID], "resume", {}),
        (["revoke", ASID, "--yes", "--reason", "gone"], "revoke", {"reason": "gone"}),
    ],
)
def test_state_changes(run, logged_in, argv, path, body):
    route = respx.post(f"{API}/getai-agents/{ASID}/{path}").mock(return_value=_ok(AGENT))

    code, _, _ = run("agents", *argv)

    assert code == 0 and json.loads(route.calls.last.request.content) == body


@respx.mock
def test_revoking_an_agent_asks_first_and_no_answer_means_no(run, logged_in, monkeypatch):
    route = respx.post(f"{API}/getai-agents/{ASID}/revoke").mock(return_value=_ok(AGENT))

    monkeypatch.setattr(agents_module, "confirm", lambda question: False)

    code, out, _ = run("agents", "revoke", ASID)

    assert code == 1 and "Cancelled." in out and not route.called

    monkeypatch.setattr(agents_module, "confirm", lambda question: True)

    assert run("agents", "revoke", ASID)[0] == 0 and route.called


@respx.mock
def test_revoking_with_no_terminal_and_no_yes_fails_safely(run, logged_in, monkeypatch):
    route = respx.post(f"{API}/getai-agents/{ASID}/revoke").mock(return_value=_ok(AGENT))

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    code, _, err = run("agents", "revoke", ASID)

    assert code == 1 and "--yes" in err and not route.called


#
# keys
#


@respx.mock
def test_keys_list(run, logged_in):
    respx.get(f"{API}/getai-agents/{ASID}/keys").mock(
        return_value=_ok({"items": [_key("k1"), _key("k2", "revoked")]})
    )

    code, out, _ = run("keys", "list", ASID)

    assert code == 0 and "k1" in out and "k2" in out and "KID" in out


@respx.mock
def test_add_generated_writes_a_private_file_and_sends_only_the_public_key(
    run, logged_in, tmp_path
):
    out_path = tmp_path / "k.pem"
    route = respx.post(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok(_key(), 201))

    code, out, _ = run(
        "keys", "add", ASID, "--generate", "--out", str(out_path), "--alg", "ES256",
        "--label", "main", "--expires-in-days", "30",
    )  # fmt: skip

    body = json.loads(route.calls.last.request.content)

    assert code == 0 and "Private key written" in out
    assert body["public_jwk"]["kty"] == "EC" and body["label"] == "main" and "expires_at" in body
    assert AgentKey.from_file(out_path).alg == "ES256"
    assert stat.S_IMODE(os.stat(out_path).st_mode) == 0o600


@respx.mock
def test_add_generated_removes_the_file_if_the_registry_refuses(run, logged_in, tmp_path):
    out_path = tmp_path / "k.pem"

    respx.post(f"{API}/getai-agents/{ASID}/keys").mock(
        return_value=_ok({"code": "key_limit", "error": "full"}, 409)
    )

    code, _, _ = run("keys", "add", ASID, "--generate", "--out", str(out_path))

    assert code == 1 and not out_path.exists()


@respx.mock
def test_add_usage_errors_make_no_request(run, logged_in, tmp_path):
    code, _, err = run("keys", "add", ASID, "--generate")

    assert code == 1 and "--out" in err

    pub = tmp_path / "pub.json"
    pub.write_text("{}")

    code, _, err = run("keys", "add", ASID, "--public-key", str(pub), "--out", "x")

    assert code == 1 and "--generate" in err and not respx.calls


@respx.mock
def test_add_a_public_key_from_a_jwk_or_a_pem_file(run, logged_in, tmp_path):
    from cryptography.hazmat.primitives import serialization

    route = respx.post(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok(_key(), 201))
    key = AgentKey.generate("ES256")

    jwk_file = tmp_path / "pub.json"
    jwk_file.write_text(json.dumps(key.public_jwk))

    pem_file = tmp_path / "pub.pem"
    pem_file.write_bytes(
        key._private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )

    assert run("keys", "add", ASID, "--public-key", str(jwk_file))[0] == 0
    assert run("keys", "add", ASID, "--public-key", str(pem_file))[0] == 0

    sent = [json.loads(c.request.content)["public_jwk"] for c in route.calls]

    assert sent == [key.public_jwk, key.public_jwk]


@respx.mock
def test_a_private_or_unreadable_public_key_file_is_refused_before_any_request(
    run, logged_in, tmp_path
):
    private = tmp_path / "private.pem"
    AgentKey.generate().to_file(private)

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")

    array = tmp_path / "array.json"
    array.write_text("[]")

    junk = tmp_path / "junk.txt"
    junk.write_text("hello")

    for path, text in (
        (private, "private key"),
        (broken, "valid JSON"),
        (array, "neither"),
        (junk, "neither"),
        (tmp_path / "missing", "Can't read"),
    ):
        code, _, err = run("keys", "add", ASID, "--public-key", str(path))

        assert code == 1 and text in err

    assert not respx.calls


@respx.mock
def test_revoking_the_only_active_key_asks_first(run, logged_in, monkeypatch):
    respx.get(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok({"items": [_key("k1")]}))
    route = respx.post(f"{API}/getai-agents/{ASID}/keys/k1/revoke").mock(
        return_value=_ok(_key("k1", "revoked"))
    )

    monkeypatch.setattr(keys_module, "confirm", lambda question: False)

    code, out, _ = run("keys", "revoke", ASID, "k1")

    assert code == 1 and "Cancelled." in out and not route.called

    monkeypatch.setattr(keys_module, "confirm", lambda question: True)

    assert run("keys", "revoke", ASID, "k1")[0] == 0 and route.called


@respx.mock
def test_revoking_one_of_two_keys_or_with_yes_does_not_ask(run, logged_in, monkeypatch):
    def refuse(question):
        raise AssertionError("asked")

    monkeypatch.setattr(keys_module, "confirm", refuse)

    respx.get(f"{API}/getai-agents/{ASID}/keys").mock(
        return_value=_ok({"items": [_key("k1"), _key("k2")]})
    )
    respx.post(f"{API}/getai-agents/{ASID}/keys/k1/revoke").mock(
        return_value=_ok(_key("k1", "revoked"))
    )

    assert run("keys", "revoke", ASID, "k1", "--reason", "old")[0] == 0
    assert run("keys", "revoke", ASID, "k1", "--yes")[0] == 0


#
# rotate
#

TOKEN_URL = f"{API}/agent-mcp/oauth/token"


def _rotate_mocks(keys, agent=AGENT, token=None, revoke=None):
    respx.get(f"{API}/getai-agents/{ASID}").mock(return_value=_ok(agent))
    respx.get(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok({"items": keys}))
    add = respx.post(f"{API}/getai-agents/{ASID}/keys").mock(return_value=_ok(_key("new"), 201))
    issued = respx.post(TOKEN_URL).mock(
        return_value=token or _ok({"access_token": "t", "expires_in": 600})
    )
    revoked = respx.post(f"{API}/getai-agents/{ASID}/keys/old/revoke").mock(
        return_value=revoke or _ok(_key("old", "revoked"))
    )

    return add, issued, revoked


@respx.mock
def test_rotate_adds_proves_then_revokes_the_old_key(run, logged_in, tmp_path):
    out_path = tmp_path / "new.pem"
    add, issued, revoked = _rotate_mocks([_key("old")])

    code, out, _ = run("keys", "rotate", ASID, "--out", str(out_path), "--label", "v2")

    assert code == 0 and "Revoked the old key old" in out
    assert add.called and issued.called and revoked.called
    assert json.loads(revoked.calls.last.request.content) == {"reason": "rotated"}
    assert (
        AgentKey.from_file(out_path).public_jwk
        == json.loads(add.calls.last.request.content)["public_jwk"]
    )

    order = [c.request.url.path for c in respx.calls]

    assert order.index("/v1/agent-mcp/oauth/token") < order.index(
        f"/v1/getai-agents/{ASID}/keys/old/revoke"
    )


@respx.mock
def test_rotate_json(run, logged_in, tmp_path):
    _rotate_mocks([_key("old")])

    code, out, _ = run("keys", "rotate", ASID, "--out", str(tmp_path / "n.pem"), "--json")

    assert code == 0 and set(json.loads(out)) == {"new_key", "revoked_key"}


@respx.mock
def test_rotate_never_revokes_if_the_new_key_cannot_get_a_token(run, logged_in, tmp_path):
    out_path = tmp_path / "new.pem"
    _, _, revoked = _rotate_mocks([_key("old")], token=_ok({"error": "invalid_client"}, 401))

    code, _, err = run("keys", "rotate", ASID, "--out", str(out_path))

    assert code == 1 and "nothing was revoked" in err
    assert not revoked.called
    assert out_path.exists()


@respx.mock
def test_rotate_says_how_to_finish_if_the_old_key_cannot_be_revoked(run, logged_in, tmp_path):
    _rotate_mocks([_key("old")], revoke=_ok({"error": "boom"}, 500))

    code, _, err = run("keys", "rotate", ASID, "--out", str(tmp_path / "n.pem"))

    assert code == 1 and "Both keys are active" in err and "keys revoke" in err


@respx.mock
@pytest.mark.parametrize(
    "agent, keys, text",
    [
        (AGENT | {"status": "suspended"}, [_key("old")], "only an active AI agent"),
        (AGENT, [_key("old", "revoked")], "no active key"),
        (AGENT, [_key("old"), _key("other")], "two active keys"),
    ],
)
def test_rotate_refuses_states_it_cannot_handle_and_writes_nothing(
    run, logged_in, tmp_path, agent, keys, text
):
    out_path = tmp_path / "new.pem"
    add, _, revoked = _rotate_mocks(keys, agent=agent)

    code, _, err = run("keys", "rotate", ASID, "--out", str(out_path))

    assert code == 1 and text in err
    assert not add.called and not revoked.called and not out_path.exists()


@respx.mock
def test_rotate_removes_the_new_key_file_if_the_registry_refuses_the_key(run, logged_in, tmp_path):
    out_path = tmp_path / "new.pem"
    add, _, revoked = _rotate_mocks([_key("old")])
    add.mock(return_value=_ok({"code": "key_limit", "error": "full"}, 409))

    code, _, _ = run("keys", "rotate", ASID, "--out", str(out_path))

    assert code == 1 and not out_path.exists() and not revoked.called


@respx.mock
def test_a_network_failure_while_adding_a_key_keeps_the_private_key_file(run, logged_in, tmp_path):
    out_path = tmp_path / "k.pem"

    respx.post(f"{API}/getai-agents/{ASID}/keys").mock(side_effect=httpx.ReadTimeout("slow"))

    code, _, err = run("keys", "add", ASID, "--generate", "--out", str(out_path))

    assert code == 1 and "may or may not be registered" in err
    assert out_path.exists()
