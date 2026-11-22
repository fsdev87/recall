from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(prefix="/corrections", tags=["corrections"])


@router.post("/{correction_id}/apply", responses=NOT_BUILT)
def apply_correction(correction_id: int):
    raise not_built("P3")


@router.post("/{correction_id}/dismiss", responses=NOT_BUILT)
def dismiss_correction(correction_id: int):
    raise not_built("P3")
