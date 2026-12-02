"""Operations on the operator (the organization): VOC status."""

from __future__ import annotations

from ..._models import VocStatus
from .._operation import Operation, build_path


def get_voc() -> Operation[VocStatus]:
    """GET /getai-operator/voc: the stored VOC status (no recomputation, so no reason)."""
    return Operation(method="GET", path=build_path("getai-operator", "voc"), model=VocStatus)
