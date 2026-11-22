from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(tags=["inbox"])


@router.get("/inbox", responses=NOT_BUILT)
def inbox():
    raise not_built("P3")
