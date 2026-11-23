# src/getai_sdk/__init__.py
from importlib.metadata import version

from getai_sdk._client import GetaiClient
from getai_sdk._errors import GetaiError

__version__ = version("getai-sdk")

# Public SDK members
__all__ = [
    "AgentIdentity",
    "AgentKey",
    "GetaiClient",
    "GetaiError",
    "VocRequiredError",
    "__version__",
    "lookup",
]
