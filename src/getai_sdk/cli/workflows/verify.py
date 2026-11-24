"""``getai verify``: start or reuse a VOC verification for the logged-in user."""

from __future__ import annotations

from ..._client import AsyncGetaiClient
from ..output.prompts import Confirm
from ..private_ops.verification import VerificationResult


async def verify(client: AsyncGetaiClient, *, confirm: Confirm) -> VerificationResult:
    """Confirms before a new (credit-using) verification; not when reusing one in progress."""
    raise NotImplementedError
