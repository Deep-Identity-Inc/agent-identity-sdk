"""Operator models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .lookup import parse_json_iso_date


@dataclass(frozen=True)
class VocStatus:
    satisfied: bool
    reason: str | None  # no_admin_user | no_verification_session | no_passing_session
    checked_at: datetime | None  # None until the registry has evaluated the VOC once

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VocStatus:
        satisfied = data["satisfied"]
        reason = data.get("reason")

        if not isinstance(satisfied, bool):
            raise TypeError("satisfied")

        if reason is not None and not isinstance(reason, str):
            raise TypeError("reason")

        return cls(
            satisfied=satisfied,
            reason=reason,
            checked_at=parse_json_iso_date(data.get("checked_at")),
        )
