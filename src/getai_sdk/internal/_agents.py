from datetime import datetime

from .._data_models import Agent, SelfAsserted


class AgentsCore:
    """
    Core operations for the sync and async Agents operations; include's no IO
    """

    pass


class Agents:
    """
    Internal agents class exported as an instance on the GetaiClient class
    """

    def __init__(self):
        # NOTE: I am unclear on what's required to go here for now. We are going
        # NOTE: to need similar requirements from the SDK & CLI agent tools to
        # NOTE: then be constructing this class
        pass

    def register(
        self,
        name: str,
        *,
        description: str | None = None,
        self_asserted: SelfAsserted | None = None,
    ) -> Agent:
        # TODO: Build the agent registration SDK functionality

        constructed_self_asserted = self_asserted if self_asserted is not None else SelfAsserted()

        test_date = datetime.today()
        return Agent(
            asid="ASID-AGT-jh34h",
            name="test",
            status="active",
            require_dpop=True,
            self_asserted=constructed_self_asserted,
            active_key_count=1,
            created_at=test_date,
            updated_at=test_date,
            revoked_at=test_date,
            suspended_at=test_date,
        )


class AsyncAgents:
    """
    Internal async agents class exported as an instance on the AsyncGetaiClient class
    """

    def __init__(self):
        # NOTE: I am unclear on what's required to go here for now. We are going
        # NOTE: to need similar requirements from the SDK & CLI agent tools to
        # NOTE: then be constructing this class
        pass
