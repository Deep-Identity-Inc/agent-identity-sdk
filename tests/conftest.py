"""Shared test helpers."""

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from getai_sdk import AgentKey, AgentRecord, RecordKey

ASID = "ASID-AGT-TEST"
URL = "https://tool.example/api/run"


def make_record(
    key: AgentKey,
    *,
    status: Any = "active",
    key_status: str = "active",
    expires_in_days: int = 30,
    revoked: bool = False,
) -> AgentRecord:
    now = datetime.now(timezone.utc)

    return AgentRecord(
        asid=ASID,
        kind="key",
        status=status,
        status_changed_at=None,
        verified=True,
        verified_at=now,
        created_at=now,
        name="test",
        keys=[
            RecordKey(
                kid="kid1",
                alg=key.alg,
                public_jwk=key.public_jwk,
                status=key_status,
                expires_at=now + timedelta(days=expires_in_days),
                revoked_at=now if revoked else None,
            )
        ],
    )


@pytest.fixture(params=["EdDSA", "ES256"])
def key(request: pytest.FixtureRequest) -> AgentKey:
    return AgentKey.generate(request.param)


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retry waits are skipped; the list holds the delays that were asked for."""
    import anyio

    delays: list[float] = []

    async def fake_async(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("getai_sdk.internal._http.time.sleep", delays.append)
    monkeypatch.setattr(anyio, "sleep", fake_async)

    return delays


@pytest.fixture(autouse=True)
def config_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Every test gets its own config directory: nothing touches the real ``~/.config``."""
    home = tmp_path_factory.mktemp("config")

    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home))

    return home
