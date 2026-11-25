from functools import cache

from ._errors import NotFoundError
from ._models.lookup import AgentRecord
from .internal._http import AsyncHttpClient, HttpClient

PUBLIC_PROOF_API = "https://api.proof.deepidv.com"
# PUBLIC_PROOF_API = "https://staging-api.proof.deepidv.com"  # Test dev api


@cache
def _http_client() -> HttpClient:
    return HttpClient(auth=None, base_url=PUBLIC_PROOF_API)


@cache
def _async_http_client() -> AsyncHttpClient:
    return AsyncHttpClient(auth=None, base_url=PUBLIC_PROOF_API)


def lookup(asid: str) -> AgentRecord | None:
    """
    Does a public lookup of a n ASID and returns the corresponding
    AgentRecord or None if no agent was found for the provided ASID.
    """

    try:
        agent_record = _http_client().get(f"v1/agent/{asid}", model=AgentRecord)
    except NotFoundError:
        return None

    return agent_record


async def async_lookup(asid: str) -> AgentRecord | None:
    """
    Does a public lookup of a n ASID and returns the corresponding
    AgentRecord or None if no agent was found for the provided ASID.
    """

    try:
        agent_record = await _async_http_client().get(f"v1/agent/{asid}", model=AgentRecord)
    except NotFoundError:
        return None

    return agent_record
