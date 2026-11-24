"""Operations on the operator (the organization): VOC status."""

from __future__ import annotations

from ..._models import VocStatus
from .._operation import Operation


def get_voc() -> Operation[VocStatus]:
    """GET /overview (status part)."""
    raise NotImplementedError
