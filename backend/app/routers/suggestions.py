"""R3: the one place that can write to the calendar, and only when the user approves."""

import datetime as dt
import logging
from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DB, UserId
from app.errors import Refused
from app.models import FACT_MODELS, CalendarSuggestion
from app.schemas import SuggestionOut
from app.services import audit, calendar, facts

router = APIRouter(prefix="/suggestions", tags=["suggestions"])
log = logging.getLogger("recall.suggestions")
SuggestionStatus = Literal["suggested", "approved", "dismissed", "created", "failed", "stale"]


@router.get("", response_model=list[SuggestionOut])
def list_suggestions(db: DB, user_id: UserId, status: SuggestionStatus | None = None):
    query = select(CalendarSuggestion).where(CalendarSuggestion.user_id == user_id)
    if status:
        query = query.where(CalendarSuggestion.status == status)
    return db.scalars(query.order_by(CalendarSuggestion.id.desc())).all()


def _locked(db, user_id, suggestion_id: int) -> CalendarSuggestion:
    row = db.scalar(
        select(CalendarSuggestion)
        .where(CalendarSuggestion.id == suggestion_id, CalendarSuggestion.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not row:
        raise Refused(404, "Suggestion not found")
    return row


def _event_key(db, row: CalendarSuggestion) -> str:
    """The same for every version of a fact, so a fact can only ever have one event."""
    fact = db.get(FACT_MODELS[row.source_fact_type], row.source_fact_id)
    if fact is None:
        return f"{row.user_id}:{row.id}:{row.created_at}"
    root = facts.lineage(db, fact)[0]
    return f"{row.user_id}:{row.source_fact_type}:{root.id}:{root.created_at}"


@router.post("/{suggestion_id}/approve", response_model=SuggestionOut)
def approve_suggestion(db: DB, user_id: UserId, suggestion_id: int):
    # The row stays locked during the write, so a double click waits and then sees "created".
    row = _locked(db, user_id, suggestion_id)
    if row.status == "created":
        return row
    if row.status not in ("suggested", "approved", "failed"):
        raise Refused(409, f"This suggestion is {row.status}")
    if not calendar.is_configured():
        raise Refused(503, "Google Calendar is not configured")

    key = _event_key(db, row)
    row.status, row.decided_at = "approved", dt.datetime.now(dt.timezone.utc)
    try:
        event_id = calendar.apply_suggestion(row, key)
    except Exception:
        log.exception("suggestion %s could not be written to the calendar", row.id)
        row.status = "failed"
        audit.record(db, user_id, "system", "suggestion.failed", "suggestion", row.id)
        db.commit()
        raise Refused(502, "Google Calendar did not accept it. You can try again.") from None

    row.status, row.calendar_event_id = "created", event_id
    if row.action == "delete" and row.entry_id is None:
        row.title = "Deleted event"  # its entry is gone, so its content goes too (R9)
    audit.record(db, user_id, "user", "suggestion.approved", "suggestion", row.id, after={"action": row.action})
    db.commit()
    return row


@router.post("/{suggestion_id}/dismiss", response_model=SuggestionOut)
def dismiss_suggestion(db: DB, user_id: UserId, suggestion_id: int):
    row = _locked(db, user_id, suggestion_id)
    if row.status == "dismissed":
        return row
    if row.status not in ("suggested", "failed"):
        raise Refused(409, f"This suggestion is {row.status}")
    row.status, row.decided_at = "dismissed", dt.datetime.now(dt.timezone.utc)
    audit.record(db, user_id, "user", "suggestion.dismissed", "suggestion", row.id)
    db.commit()
    return row
