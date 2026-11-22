from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(tags=["privacy"])


@router.get("/export", responses=NOT_BUILT)
def export_data():
    raise not_built("P3")


@router.delete("/me/data", responses=NOT_BUILT)
def delete_my_data():
    raise not_built("P3")
