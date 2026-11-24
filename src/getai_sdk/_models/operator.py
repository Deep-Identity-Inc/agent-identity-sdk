"""Operator models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class VocStatus:
    satisfied: bool
    reason: str | None  # no_admin_user | no_verification_session | no_passing_session
    checked_at: datetime

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VocStatus:
        raise NotImplementedError
