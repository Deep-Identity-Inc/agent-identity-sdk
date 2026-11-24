import logging

import pytest

from getai_sdk import GetaiClient, GetaiError

logger = logging.getLogger(__name__)


def test_invalid_client_instantiation():
    with pytest.raises(GetaiError):
        _test_client = GetaiClient()
