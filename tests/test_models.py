"""Unit checks for timestamp parsing, the response models and the request validators."""

from datetime import timedelta, timezone

import pytest

from getai_sdk import InvalidInputError
from getai_sdk._errors import GetaiError
from getai_sdk._models._dates import parse_json_iso_date, parse_required_iso_date
from getai_sdk._models.agents import Agent, AgentPage, SelfAsserted
from getai_sdk._models.keys import Key, KeyList
from getai_sdk._models.operator import VocStatus
from getai_sdk.internal._operation import (
    build_path,
    validate_description,
    validate_name,
    validate_self_asserted,
)

#
# Dates
#


@pytest.mark.parametrize(
    "text",
    [
        "2026-11-25T13:35:00+00:00",
        "2026-11-25T13:35:00Z",
        "2026-11-25T13:35:00z",
        "2026-11-25T13:35:00",
    ],
)
def test_both_spellings_and_a_missing_offset_are_utc(text):
    parsed = parse_json_iso_date(text)

    assert parsed is not None
    assert parsed.utcoffset() == timezone.utc.utcoffset(None)
    assert (parsed.year, parsed.hour) == (2026, 13)


def test_milliseconds_and_an_offset_are_understood():
    milliseconds = parse_json_iso_date("2026-11-23T18:05:25.038Z")
    offset = parse_json_iso_date("2026-11-23T20:00:00+02:00")

    assert milliseconds is not None and milliseconds.microsecond == 38000
    assert offset is not None and offset.utcoffset() == timedelta(hours=2)


def test_a_missing_date_is_none_and_a_required_one_is_an_error():
    assert parse_json_iso_date(None) is None

    with pytest.raises(ValueError):
        parse_required_iso_date(None)


@pytest.mark.parametrize("bad", ["yesterday", "", 5, ["x"]])
def test_a_bad_date_is_a_value_error(bad):
    with pytest.raises(ValueError):
        parse_json_iso_date(bad)


#
# Models
#

AGENT = {
    "asid": "ASID-AGT-1",
    "name": "bot",
    "description": None,
    "status": "active",
    "require_dpop": True,
    "self_asserted": {"vendor": "acme", "unknown": "ignored"},
    "active_key_count": 1,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-02T00:00:00Z",
    "suspended_at": None,
    "revoked_at": None,
}

KEY = {
    "kid": "k1",
    "alg": "EdDSA",
    "status": "active",
    "public_jwk": {"kty": "OKP"},
    "label": None,
    "expires_at": "2027-01-01T00:00:00Z",
    "revoked_at": None,
}


def test_an_agent_is_parsed():
    agent = Agent.from_dict(AGENT)

    assert agent.asid == "ASID-AGT-1"
    assert agent.self_asserted == SelfAsserted(vendor="acme")
    assert agent.suspended_at is None and agent.created_at.tzinfo is not None


def test_a_null_self_asserted_is_empty():
    assert Agent.from_dict(AGENT | {"self_asserted": None}).self_asserted == SelfAsserted()


@pytest.mark.parametrize(
    "change",
    [
        {"require_dpop": "yes"},
        {"active_key_count": True},
        {"active_key_count": "1"},
        {"name": 5},
        {"description": 5},
        {"self_asserted": {"vendor": 5}},
    ],
)
def test_an_agent_with_the_wrong_types_is_refused(change):
    with pytest.raises(TypeError):
        Agent.from_dict(AGENT | change)


def test_an_agent_missing_a_field_is_a_key_error():
    with pytest.raises(KeyError):
        Agent.from_dict({k: v for k, v in AGENT.items() if k != "asid"})


def test_a_page():
    page = AgentPage.from_dict({"items": [AGENT], "next_cursor": "c"})

    assert [a.asid for a in page.items] == ["ASID-AGT-1"] and page.next_cursor == "c"
    assert AgentPage.from_dict({"items": []}).next_cursor is None

    with pytest.raises(TypeError):
        AgentPage.from_dict({"items": "nope"})


def test_a_key_and_a_key_list():
    assert Key.from_dict(KEY).kid == "k1"
    assert [k.kid for k in KeyList.from_dict({"items": [KEY]}).items] == ["k1"]

    with pytest.raises(TypeError):
        Key.from_dict(KEY | {"public_jwk": "x"})

    with pytest.raises(TypeError):
        Key.from_dict(KEY | {"label": 5})

    with pytest.raises(TypeError):
        KeyList.from_dict({"items": {}})


def test_voc_status():
    voc = VocStatus.from_dict({"satisfied": False, "reason": "no_admin_user", "checked_at": None})

    assert voc.satisfied is False and voc.reason == "no_admin_user" and voc.checked_at is None

    with pytest.raises(TypeError):
        VocStatus.from_dict({"satisfied": "no"})

    with pytest.raises(TypeError):
        VocStatus.from_dict({"satisfied": True, "reason": 5})


#
# Validators and paths
#


def test_build_path_quotes_each_segment():
    assert build_path("getai-agents", "a/b?c#d", "keys") == "/getai-agents/a%2Fb%3Fc%23d/keys"


@pytest.mark.parametrize("segment", ["", ".", ".."])
def test_build_path_refuses_segments_that_change_the_route(segment):
    with pytest.raises(GetaiError):
        build_path("a", segment)


def test_name_is_trimmed_and_bounded():
    assert validate_name("  bot ") == "bot"

    for bad in ["", "   ", "x" * 81, 5]:
        with pytest.raises(InvalidInputError):
            validate_name(bad)  # type: ignore[arg-type]

    assert validate_name("x" * 80)


def test_description_is_bounded():
    assert validate_description(None) is None
    assert validate_description("x" * 500)

    for bad in ["x" * 501, 5]:
        with pytest.raises(InvalidInputError):
            validate_description(bad)  # type: ignore[arg-type]


def test_self_asserted_allows_only_known_short_strings():
    assert validate_self_asserted(None) is None
    assert validate_self_asserted({"vendor": "acme"}) == {"vendor": "acme"}

    for bad in [{"other": "x"}, {"vendor": 5}, {"vendor": "x" * 201}, "text"]:
        with pytest.raises(InvalidInputError):
            validate_self_asserted(bad)  # type: ignore[arg-type]
