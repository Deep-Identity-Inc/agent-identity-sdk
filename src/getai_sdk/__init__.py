# src/getai_sdk/__init__.py
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

from getai_sdk._agent_key import AgentKey
from getai_sdk._attestation import async_verify_attestation, verify_attestation
from getai_sdk._client import AsyncGetaiClient, GetaiClient
from getai_sdk._errors import (
    APIError,
    AttestationError,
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

try:
    __version__ = _version("getai-sdk")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0+unknown"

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
    "AttestationError",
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
    "async_verify_attestation",
    "lookup",
    "verify_attestation",
]
