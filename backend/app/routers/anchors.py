from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(prefix="/anchors", tags=["anchors"])


@router.get("", responses=NOT_BUILT)
def list_anchors():
    raise not_built("P2")


@router.put("/{anchor_id}", responses=NOT_BUILT)
def set_anchor_date(anchor_id: int):
    raise not_built("P2")
