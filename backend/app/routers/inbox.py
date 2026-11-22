from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DB, UserId
from app.models import CalendarSuggestion, Conflict, Entry, PendingCorrection
from app.routers.conflicts import conflict_out
from app.schemas import InboxOut
from app.services.suggestions import WAITING

router = APIRouter(tags=["inbox"])


@router.get("/inbox", response_model=InboxOut)
def inbox(db: DB, user_id: UserId):
    def waiting(model, *where):
        return db.scalars(select(model).where(model.user_id == user_id, *where).order_by(model.id.desc())).all()

    open_conflicts = waiting(Conflict, Conflict.status == "open")
    return {
        "entries": waiting(Entry, Entry.status == "review"),
        "conflicts": [shown for row in open_conflicts if (shown := conflict_out(db, row))],
        "corrections": waiting(PendingCorrection, PendingCorrection.status == "proposed"),
        "suggestions": waiting(CalendarSuggestion, CalendarSuggestion.status.in_(WAITING)),
    }
