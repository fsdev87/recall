"""Deleting an entry (R9). Offers calendar deletions as suggestions and never calls the calendar (R3)."""

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from app.models import FACT_MODELS, AuditLog, CalendarSuggestion, Conflict, Entry, Mention, PendingCorrection
from app.services import identity


def delete_entry(db: Session, entry: Entry) -> None:
    """The caller commits."""
    entry_id, user_id = entry.id, entry.user_id
    fact_ids = {
        name: list(db.scalars(select(model.id).where(model.entry_id == entry_id)))
        for name, model in FACT_MODELS.items()
    }
    fact_ids = {name: ids for name, ids in fact_ids.items() if ids}
    people = set(
        db.scalars(select(Mention.person_id).where(Mention.entry_id == entry_id, Mention.person_id.is_not(None)))
    )

    _replace_suggestions_with_delete_offers(db, entry_id, user_id, fact_ids)

    # These point at facts by (type, id), so no foreign key can cascade to them.
    for name, ids in fact_ids.items():
        db.execute(
            delete(Conflict).where(
                Conflict.user_id == user_id,
                Conflict.fact_type == name,
                or_(Conflict.fact_a_id.in_(ids), Conflict.fact_b_id.in_(ids)),
            )
        )
        db.execute(
            delete(PendingCorrection).where(
                PendingCorrection.user_id == user_id,
                PendingCorrection.fact_type == name,
                PendingCorrection.fact_id.in_(ids),
            )
        )
    # The audit log holds copies of the content (raw extractions, before and after values).
    targets = [and_(AuditLog.target_type == "entry", AuditLog.target_id == entry_id)]
    targets += [and_(AuditLog.target_type == name, AuditLog.target_id.in_(ids)) for name, ids in fact_ids.items()]
    db.execute(delete(AuditLog).where(AuditLog.user_id == user_id, or_(*targets)))

    db.execute(delete(Entry).where(Entry.id == entry_id))  # cascades to facts, mentions and revisions
    db.expire_all()
    identity.delete_unreferenced_people(db, people)
    db.add(
        AuditLog(user_id=user_id, actor="user", action="entry.deleted", target_type="entry", target_id=entry_id)
    )


def _replace_suggestions_with_delete_offers(db: Session, entry_id: int, user_id, fact_ids: dict) -> None:
    scope = [CalendarSuggestion.entry_id == entry_id]
    scope += [
        and_(CalendarSuggestion.source_fact_type == name, CalendarSuggestion.source_fact_id.in_(ids))
        for name, ids in fact_ids.items()
    ]
    suggestions = db.scalars(
        select(CalendarSuggestion)
        .where(CalendarSuggestion.user_id == user_id, or_(*scope))
        .order_by(CalendarSuggestion.id)
    ).all()

    live: dict[str, CalendarSuggestion] = {}  # event id -> the suggestion that last wrote it
    removed: set[str] = set()
    for row in suggestions:
        # An event id means the event was written, even if that suggestion has since gone stale.
        if row.calendar_event_id:
            if row.action == "delete" and row.status == "created":
                removed.add(row.calendar_event_id)
            else:
                live[row.calendar_event_id] = row
    for event_id, row in live.items():
        if event_id in removed:
            continue
        db.add(
            CalendarSuggestion(
                user_id=user_id,
                entry_id=None,
                source_fact_type=row.source_fact_type,
                source_fact_id=row.source_fact_id,
                action="delete",
                title=row.title,
                start_date=row.start_date,
                start_time=row.start_time,
                all_day=row.all_day,
                recurrence=row.recurrence,
                status="suggested",
                calendar_event_id=event_id,
            )
        )
    for row in suggestions:
        db.delete(row)
    db.flush()
