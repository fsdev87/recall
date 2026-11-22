from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built
from app.schemas import CommitmentState, Direction

router = APIRouter(tags=["commitments"])


@router.get("/commitments", responses=NOT_BUILT)
def list_commitments(state: CommitmentState | None = None, direction: Direction | None = None):
    raise not_built("P3")


@router.post("/commitments/{commitment_id}/done", responses=NOT_BUILT)
def mark_done(commitment_id: int):
    raise not_built("P3")


@router.get("/dashboard", responses=NOT_BUILT)
def dashboard():
    raise not_built("P3")
