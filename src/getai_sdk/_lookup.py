import asyncio
import threading
import weakref

from ._errors import NotFoundError
from ._models.lookup import AgentRecord
from .internal._http import DEFAULT_PROOF_API, PROOF_API_ENV, AsyncHttpClient, HttpClient, env_url
from .internal._operation import build_path

# One client per proof API URL (the URL is read from ``GETAI_PROOF_API`` on each call, so a
# test or a staging setup can change it), and, for async, one per running event loop: an
# httpx async client can't be used from a loop other than the one that first used it.
_lock = threading.Lock()
_clients: dict[str, HttpClient] = {}
_async_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, AsyncHttpClient]] = (
    weakref.WeakKeyDictionary()
)


def _http_client() -> HttpClient:
    url = env_url(PROOF_API_ENV, DEFAULT_PROOF_API)

    with _lock:
        if url not in _clients:
            _clients[url] = HttpClient(auth=None, base_url=url)

        return _clients[url]


def _async_http_client() -> AsyncHttpClient:
    url = env_url(PROOF_API_ENV, DEFAULT_PROOF_API)
    loop = asyncio.get_running_loop()

    with _lock:
        per_loop = _async_clients.setdefault(loop, {})

        if url not in per_loop:
            per_loop[url] = AsyncHttpClient(auth=None, base_url=url)

        return per_loop[url]


def lookup(asid: str) -> AgentRecord | None:
    """
    Does a public lookup of an ASID and returns the corresponding AgentRecord, or None if no
    agent was found for it. The service is ``https://api.proof.deepidv.com`` unless
    ``GETAI_PROOF_API`` is set.
    """

    try:
        agent_record = _http_client().get(build_path("v1", "agent", asid), model=AgentRecord)
    except NotFoundError:
        return None

    return agent_record


async def async_lookup(asid: str) -> AgentRecord | None:
    """``lookup``, async."""

    try:
        agent_record = await _async_http_client().get(
            build_path("v1", "agent", asid), model=AgentRecord
        )
    except NotFoundError:
        return None

    return agent_record
