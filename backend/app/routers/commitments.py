import datetime as dt

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DB, UserId
from app.errors import Refused
from app.models import Commitment, Event
from app.schemas import CommitmentOut, CommitmentState, DashboardOut, Direction
from app.services import changes, dates, facts

router = APIRouter(tags=["commitments"])
UPCOMING_DAYS = 14


def _current(db, user_id, *where) -> list[Commitment]:
    return db.scalars(
        select(Commitment)
        .where(Commitment.user_id == user_id, facts.current(Commitment), *where)
        .order_by(Commitment.due_date.asc().nulls_last(), Commitment.id)
    ).all()


@router.get("/commitments", response_model=list[CommitmentOut])
def list_commitments(db: DB, user_id: UserId, state: CommitmentState | None = None, direction: Direction | None = None):
    where = [Commitment.state == state] if state else []
    if direction:
        where.append(Commitment.direction == direction)
    return _current(db, user_id, *where)


@router.post("/commitments/{commitment_id}/done", response_model=CommitmentOut)
def mark_done(db: DB, user_id: UserId, commitment_id: int):
    found = facts.get_owned(db, user_id, "commitment", commitment_id, lock=True)
    live = facts.latest(db, found)
    if not live:
        raise Refused(409, "This commitment is not part of your memory")
    if live.state != "done":
        live = changes.apply_edit(db, live, {"state": "done"}, "user_edit")
        db.commit()
    return live


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(db: DB, user_id: UserId):
    today = dates.today()
    still_open = _current(db, user_id, Commitment.state == "open")
    completed = _current(db, user_id, Commitment.state == "done")
    completed.sort(key=lambda c: (c.completed_at.isoformat() if c.completed_at else "", c.id), reverse=True)
    upcoming = db.scalars(
        select(Event)
        .where(
            Event.user_id == user_id,
            Event.modality.in_(("planned", "tentative")),
            Event.event_date >= today,
            Event.event_date <= today + dt.timedelta(days=UPCOMING_DAYS),
            facts.current(Event),
        )
        .order_by(Event.event_date, Event.event_time, Event.id)
    ).all()
    return {
        "i_owe": [c for c in still_open if c.direction == "i_owe"],
        "owed_to_me": [c for c in still_open if c.direction == "owed_to_me"],
        "upcoming_events": upcoming,
        "overdue": [c for c in still_open if c.due_date and c.due_date < today],
        "completed": completed,
    }
