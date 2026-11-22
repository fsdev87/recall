from typing import Literal

from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


@router.get("", responses=NOT_BUILT)
def list_conflicts(status: Literal["open", "resolved"] | None = None):
    raise not_built("P3")


@router.post("/{conflict_id}/resolve", responses=NOT_BUILT)
def resolve_conflict(conflict_id: int):
    raise not_built("P3")
