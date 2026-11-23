class GetaiClient:
    "TODO: Implement"

    def __init__(self):
        pass

    def __repr__(self) -> str:
        class_name = type(self).__name__
        return f"class name: f{class_name}"


class Agents:
    """
    Internal agents class exported as an instance on the GetaiClient class
    """

    def __init__(self, client: GetaiClient):
        self._client = client
