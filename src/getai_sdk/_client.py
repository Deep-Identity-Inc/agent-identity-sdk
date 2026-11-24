import os

from ._errors import GetaiError
from .internal._agents import Agents, AsyncAgents


class GetaiClient:
    """
    Core sync getai class with operations for agent actions and key operations
    """

    def __init__(self, api_key: str | None = None):
        if api_key is None:
            api_key = os.getenv("GETAI_API_KEY")
            if api_key is None:
                raise GetaiError(
                    """No api_key was instantiated with GetaiClient and no GETAI_API_KEY was found
                    in the process env"""
                )

        self._agents = Agents()

    def __repr__(self) -> str:
        class_name = type(self).__name__
        return f"class name: {class_name}"


class AsyncGetaiClient:
    """
    Core async getai class with operations for agent actions and key operations
    """

    def __init__(self, api_key: str | None = None):
        if api_key is None:
            api_key = os.getenv("GETAI_API_KEY")
            if api_key is None:
                raise GetaiError(
                    """No api_key was instantiated with GetaiClient and no GETAI_API_KEY was found
                    in the process env"""
                )

        self._agents = AsyncAgents()

    def __repr__(self) -> str:
        class_name = type(self).__name__
        return f"class name: {class_name}"
