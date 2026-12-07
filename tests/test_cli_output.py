"""Terminal rendering and confirmations."""

import json
import sys
from datetime import datetime, timezone

import pytest

from getai_sdk import GetaiError
from getai_sdk._models.agents import Agent, SelfAsserted
from getai_sdk._models.keys import Key
from getai_sdk.cli.output import printer, prompts

WHEN = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)


def _agent(**changes):
    values = {
        "asid": "ASID-AGT-1",
        "name": "bot",
        "description": "does things",
        "status": "active",
        "require_dpop": True,
        "self_asserted": SelfAsserted(vendor="acme"),
        "active_key_count": 2,
        "created_at": WHEN,
        "updated_at": WHEN,
        "suspended_at": None,
        "revoked_at": None,
    } | changes

    return Agent(**values)


def _key(**changes):
    values = {
        "kid": "k1", "alg": "EdDSA", "status": "active", "public_jwk": {"kty": "OKP"},
        "label": None, "expires_at": WHEN, "revoked_at": None,
    } | changes  # fmt: skip

    return Key(**values)


def test_format_time():
    assert printer.format_time(WHEN) == "2026-01-02 03:04 UTC"
    assert printer.format_time(None) == "-"


def test_an_agent_is_aligned_text_with_the_optional_lines_only_when_set(capsys):
    printer.print_result(_agent())

    out = capsys.readouterr().out

    assert "asid:" in out and "vendor:" in out and "acme" in out
    assert "suspended" not in out and "revoked" not in out

    printer.print_result(_agent(suspended_at=WHEN, revoked_at=WHEN))

    assert "suspended:" in capsys.readouterr().out


def test_lists_are_tables_and_an_empty_list_says_so(capsys):
    printer.print_result([_agent(), _agent(asid="ASID-AGT-2")])
    table = capsys.readouterr().out.splitlines()

    assert table[0].split() == ["ASID", "NAME", "STATUS", "KEYS", "CREATED"]
    assert len(table) == 3

    printer.print_result([_key(), _key(kid="k2", revoked_at=WHEN, label="x")])

    assert "KID" in capsys.readouterr().out

    printer.print_result([])

    assert capsys.readouterr().out.strip() == "Nothing found."


def test_a_key_shows_when_it_was_revoked(capsys):
    printer.print_result(_key(revoked_at=WHEN))

    assert "revoked:" in capsys.readouterr().out


def test_mixed_and_plain_values_still_print(capsys):
    printer.print_result([_agent(), _key()])
    printer.print_result({"a": 1, "b": None})

    out = capsys.readouterr().out

    assert "ASID-AGT-1" in out and "b: -" in out


def test_json_turns_dataclasses_and_dates_into_plain_data(capsys):
    printer.print_result({"agent": _agent(), "keys": (_key(),)}, json_output=True)

    data = json.loads(capsys.readouterr().out)

    assert data["agent"]["created_at"] == "2026-01-02T03:04:00+00:00"
    assert data["agent"]["self_asserted"]["vendor"] == "acme"
    assert data["keys"][0]["kid"] == "k1"


def test_errors_go_to_stderr(capsys):
    printer.print_error("bad")

    captured = capsys.readouterr()

    assert captured.out == "" and captured.err == "bad\n"


#
# Confirmations
#


def test_confirm_needs_a_terminal(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    with pytest.raises(GetaiError, match="--yes"):
        prompts.confirm("sure?")


@pytest.mark.parametrize(
    "answer, expected", [("y", True), (" YES ", True), ("n", False), ("", False), ("maybe", False)]
)
def test_confirm_defaults_to_no(monkeypatch, answer, expected):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: answer)

    assert prompts.confirm("sure?") is expected


def test_confirm_at_end_of_input_is_no(monkeypatch):
    def eof(prompt):
        raise EOFError

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", eof)

    assert prompts.confirm("sure?") is False
