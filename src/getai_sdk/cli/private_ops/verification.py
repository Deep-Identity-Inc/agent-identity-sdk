"""CLI-only verification operations: starting a VOC verification uses credits and a person."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...internal._operation import Operation


@dataclass(frozen=True)
class VerificationResult:
    status: str  # verified | pending
    link: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VerificationResult:
        raise NotImplementedError


def start_verification() -> Operation[VerificationResult]:
    """POST /verification. 403 not_accountable_user and 402 payment_required are errors."""
    raise NotImplementedError
