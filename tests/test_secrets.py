"""No secret may show up in a repr, a str or an error message."""

import time

import pytest

from getai_sdk import AgentIdentity, AgentKey, GetaiClient
from getai_sdk._identity import _AccessToken, _TokenRequest
from getai_sdk.internal._http import ApiKeyAuth

SECRET = "sk-planted-secret-value"


def _texts(obj) -> list[str]:
    return [repr(obj), str(obj)]


def test_the_api_key_is_never_shown():
    client = GetaiClient(api_key=SECRET)

    for obj in (client, ApiKeyAuth(SECRET)):
        assert all(SECRET not in text for text in _texts(obj))


def test_an_identity_does_not_show_its_key(key):
    identity = AgentIdentity("ASID-AGT-1", key)
    pem_body = key.to_pem().splitlines()[1]

    assert all(pem_body not in text and "PRIVATE" not in text for text in _texts(identity))


def test_a_bearer_token_and_a_client_assertion_are_hidden():
    token = _AccessToken(value=SECRET, refresh_at=time.monotonic() + 60, bound=False)
    request = _TokenRequest(
        url="https://x", headers={"Authorization": SECRET}, data={"client_assertion": SECRET}
    )

    assert all(SECRET not in text for text in _texts(token) + _texts(request))


def test_the_key_error_messages_do_not_echo_key_material():
    for bad in [
        "SECRETKEYTEXT",
        "-----BEGIN PRIVATE KEY-----\nSECRETKEYTEXT\n-----END PRIVATE KEY-----",
    ]:
        with pytest.raises(Exception) as err:
            AgentKey.from_pem(bad)

        assert "SECRETKEYTEXT" not in str(err.value)
