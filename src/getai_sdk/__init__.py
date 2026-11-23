# src/getai_sdk/__init__.py
from importlib.metadata import version

from getai_sdk._client import GetaiClient
from getai_sdk._errors import GetaiError

__version__ = version("getai-sdk")

__all__ = ["GetaiClient", "GetaiError", "__version__"]
