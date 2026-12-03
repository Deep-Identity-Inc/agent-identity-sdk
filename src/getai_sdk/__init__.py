# src/getai_sdk/__init__.py
from importlib.metadata import version as _version

from getai_sdk._agent_key import AgentKey
from getai_sdk._client import AsyncGetaiClient, GetaiClient
from getai_sdk._errors import (
    APIError,
    AuthenticationError,
    ConflictError,
    GetaiError,
    InvalidInputError,
    NotEntitledError,
    NotFoundError,
    OperatorSuspendedError,
    PermissionDeniedError,
    RateLimitError,
    TransportError,
    VocRequiredError,
)
from getai_sdk._identity import AgentIdentity
from getai_sdk._lookup import async_lookup, lookup
from getai_sdk._models import (
    Agent,
    AgentPage,
    AgentRecord,
    AgentStatus,
    Key,
    KeyList,
    RecordKey,
    SelfAsserted,
    VocStatus,
)

__version__ = _version("getai-sdk")

# Public SDK members
__all__ = [
    "APIError",
    "Agent",
    "AgentIdentity",
    "AgentKey",
    "AgentPage",
    "AgentRecord",
    "AgentStatus",
    "AsyncGetaiClient",
    "AuthenticationError",
    "ConflictError",
    "GetaiClient",
    "GetaiError",
    "InvalidInputError",
    "Key",
    "KeyList",
    "NotEntitledError",
    "NotFoundError",
    "OperatorSuspendedError",
    "PermissionDeniedError",
    "RateLimitError",
    "RecordKey",
    "SelfAsserted",
    "TransportError",
    "VocRequiredError",
    "VocStatus",
    "__version__",
    "async_lookup",
    "lookup",
]
