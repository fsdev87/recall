from typing import Literal

from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(prefix="/facts", tags=["facts"])
FactType = Literal["event", "place", "commitment", "wish", "important_date", "screenshot_item"]


@router.get("/{fact_type}/{fact_id}/history", responses=NOT_BUILT)
def fact_history(fact_type: FactType, fact_id: int):
    raise not_built("P3")


@router.patch("/{fact_type}/{fact_id}", responses=NOT_BUILT)
def edit_fact(fact_type: FactType, fact_id: int):
    raise not_built("P3")
