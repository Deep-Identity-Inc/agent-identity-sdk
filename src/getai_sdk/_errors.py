"""
Every error the SDK raises. ``except GetaiError`` catches all of them.

    GetaiError
    ├── TransportError           # never got a usable response (network, timeout, bad body)
    ├── AttestationError         # .reason; an X-UAIIP-Attestation header that doesn't verify
    └── APIError                 # the server answered non-2xx; .status, .code, .body
        ├── InvalidInputError    # .field; 400/422, and client-side validation (status None)
        ├── AuthenticationError
        ├── PermissionDeniedError
        │   ├── NotEntitledError
        │   ├── OperatorSuspendedError
        │   └── VocRequiredError # .reason
        ├── NotFoundError
        ├── ConflictError
        └── RateLimitError       # .retry_after

Messages never contain headers or the request body, so credentials can't leak
through a traceback. ``.body`` holds only the parsed error body of the response.
"""

from __future__ import annotations

from typing import Any


class GetaiError(Exception):
    """Base class of every error the SDK raises."""


class TransportError(GetaiError):
    """No usable response: a network failure, a timeout, or a body that isn't the expected shape."""


class AttestationError(GetaiError):
    """
    An ``X-UAIIP-Attestation`` header that doesn't verify. ``reason`` is one of ``malformed``,
    ``wrong_type``, ``unknown_asid``, ``not_active``, ``wrong_target``, ``body_mismatch``,
    ``stale``, ``no_usable_key``, ``bad_signature`` or ``replayed``.
    """

    def __init__(self, message: str, *, reason: str):
        super().__init__(message)

        self.reason = reason


class APIError(GetaiError):
    """The server answered non-2xx (``status`` is None only for client-side errors)."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        body: Any = None,
    ):
        super().__init__(message if status is None else f"HTTP {status}: {message}")

        self.status = status
        self.code = code
        self.body = body


class AuthenticationError(APIError):
    """Bad, revoked or sandbox API key (401)."""


class PermissionDeniedError(APIError):
    """Forbidden (403)."""


class NotEntitledError(PermissionDeniedError):
    """The organization has no Agent Pay entitlement."""


class OperatorSuspendedError(PermissionDeniedError):
    """The operator is suspended."""


class VocRequiredError(PermissionDeniedError):
    """
    The operator's verification of the organization isn't satisfied. ``reason`` is one
    of ``no_admin_user``, ``no_verification_session``, ``no_passing_session``.
    """

    def __init__(self, message: str, *, reason: str | None = None, **kwargs: Any):
        super().__init__(message, **kwargs)

        self.reason = reason


class InvalidInputError(APIError):
    """
    An input was rejected: by the server (400/422) or by client-side validation before
    any request is sent, in which case ``status`` is None. ``field`` names the input
    when it is known.
    """

    def __init__(self, message: str, *, field: str | None = None, **kwargs: Any):
        super().__init__(message, **kwargs)

        self.field = field


class NotFoundError(APIError):
    """The resource doesn't exist in the organization (404)."""


class ConflictError(APIError):
    """The request conflicts with the current state (409), e.g. a key limit or a duplicate key."""


class RateLimitError(APIError):
    """Too many requests (429). ``retry_after`` is in seconds, if the server said."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kwargs: Any):
        super().__init__(message, **kwargs)

        self.retry_after = retry_after


# Server error code -> class: every code of the registry (shared-deps `RegistryErrorCode`).
# Codes win over the status because several share one (voc_required and key_limit are 409).
_CODE_TO_ERROR: dict[str, type[APIError]] = {
    "forbidden": PermissionDeniedError,
    "not_entitled": NotEntitledError,
    "operator_suspended": OperatorSuspendedError,
    "voc_required": VocRequiredError,
    "invalid_input": InvalidInputError,
    "invalid_jwk": InvalidInputError,
    "private_key_material": InvalidInputError,
    "expiry_out_of_range": InvalidInputError,
    "agent_not_found": NotFoundError,
    "key_not_found": NotFoundError,
    "key_limit": ConflictError,
    "key_exists": ConflictError,
    "agent_not_active": ConflictError,
    "conflict": ConflictError,
    # asid_collision (503) is a server-side failure: a plain APIError carrying the code.
}

_STATUS_TO_ERROR: dict[int, type[APIError]] = {
    400: InvalidInputError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    422: InvalidInputError,
    429: RateLimitError,
}


def error_from_response(
    status: int,
    message: str,
    *,
    code: str | None = None,
    body: Any = None,
    retry_after: float | None = None,
) -> GetaiError:
    """
    Pick the error class for a non-2xx response: a recognized ``code`` first, then the
    status, and a plain ``APIError`` for anything else.
    """
    cls = _CODE_TO_ERROR.get(code) if code else None

    if cls is None:
        cls = _STATUS_TO_ERROR.get(status, APIError)

    kwargs: dict[str, Any] = {"status": status, "code": code, "body": body}

    if cls is VocRequiredError:
        reason = body.get("reason") if isinstance(body, dict) else None

        kwargs["reason"] = reason if isinstance(reason, str) else None
    elif cls is InvalidInputError:
        field = body.get("field") if isinstance(body, dict) else None

        kwargs["field"] = field if isinstance(field, str) else None
    elif cls is RateLimitError:
        kwargs["retry_after"] = retry_after

    return cls(message, **kwargs)
