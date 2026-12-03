# src/getai_sdk/__init__.py
from importlib.metadata import version

from getai_sdk._agent_key import AgentKey
from getai_sdk._client import AsyncGetaiClient, GetaiClient
from getai_sdk._errors import GetaiError
from getai_sdk._identity import AgentIdentity
from getai_sdk._lookup import async_lookup, lookup

__version__ = version("getai-sdk")

# Public SDK members
__all__ = [
    "AgentIdentity",
    "AgentKey",
    "AsyncGetaiClient",
    "GetaiClient",
    "GetaiError",
    "__version__",
    "async_lookup",
    "lookup",
]
