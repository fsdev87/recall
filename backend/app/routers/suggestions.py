from typing import Literal

from fastapi import APIRouter

from app.routers.stub import NOT_BUILT, not_built

router = APIRouter(prefix="/suggestions", tags=["suggestions"])
SuggestionStatus = Literal["suggested", "approved", "dismissed", "created", "failed", "stale"]


@router.get("", responses=NOT_BUILT)
def list_suggestions(status: SuggestionStatus | None = None):
    raise not_built("P3")


@router.post("/{suggestion_id}/approve", responses=NOT_BUILT)
def approve_suggestion(suggestion_id: int):
    # R3: when built, this is the one place that calls services/calendar.apply_suggestion.
    raise not_built("P3")


@router.post("/{suggestion_id}/dismiss", responses=NOT_BUILT)
def dismiss_suggestion(suggestion_id: int):
    raise not_built("P3")
