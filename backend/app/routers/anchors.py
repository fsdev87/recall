from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DB, UserId
from app.errors import Refused
from app.models import Commitment, Entry, Event, UserAnchor
from app.schemas import AnchorIn, AnchorOut
from app.services import audit, dates, ingest

router = APIRouter(prefix="/anchors", tags=["anchors"])


@router.get("", response_model=list[AnchorOut])
def list_anchors(db: DB, user_id: UserId):
    return db.scalars(select(UserAnchor).where(UserAnchor.user_id == user_id).order_by(UserAnchor.id)).all()


@router.put("/{anchor_id}", response_model=AnchorOut)
def set_anchor_date(anchor_id: int, body: AnchorIn, db: DB, user_id: UserId):
    anchor = db.scalar(select(UserAnchor).where(UserAnchor.id == anchor_id, UserAnchor.user_id == user_id))
    if not anchor:
        raise Refused(404, "Anchor not found")
    before = {"date": anchor.date}
    anchor.date = body.date
    audit.record(db, user_id, "user", "anchor.updated", "anchor", anchor.id, before, {"date": anchor.date})
    db.flush()

    # What is still waiting for review follows the new date. Confirmed facts only change through an edit.
    anchors = db.scalars(select(UserAnchor).where(UserAnchor.user_id == user_id)).all()
    for model, column in ((Event, "event_date"), (Commitment, "due_date")):
        waiting = db.execute(
            select(model, Entry.recorded_at, Entry.raw_text)
            .join(Entry, Entry.id == model.entry_id)
            .where(model.user_id == user_id, model.status == "pending", model.date_phrase.is_not(None))
        ).all()
        for fact, recorded_at, raw_text in waiting:
            prefer = "future"
            if model is Event:
                prefer = ingest.event_direction(fact.modality, fact.source_span, raw_text or "")
            when = dates.resolve(fact.date_phrase, recorded_at, prefer, anchors)
            if when.method.startswith("anchor"):
                setattr(fact, column, when.date)
                fact.date_resolved = when.resolved
    db.commit()
    return anchor
