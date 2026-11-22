"""Export and delete everything (SPEC 10)."""

import datetime as dt
import logging
import uuid

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    FACT_MODELS,
    AuditLog,
    CalendarSuggestion,
    Call,
    Conflict,
    Entry,
    EntryRevision,
    Event,
    Mention,
    PendingCorrection,
    Person,
    User,
    UserAnchor,
    event_people,
)
from app.services import audit

log = logging.getLogger("recall.privacy")
_INTERNAL = {"embedding", "tsv"}


def export(db: Session, user_id: uuid.UUID) -> dict:
    def rows(table, *where) -> list[dict]:
        columns = [column for column in table.c if column.key not in _INTERNAL]
        return [dict(row._mapping) for row in db.execute(select(*columns).where(*where))]

    entries = select(Entry.id).where(Entry.user_id == user_id)
    people = Person.__table__
    aliases = Person.aliases.property.mapper.class_.__table__
    data = {
        "exported_at": dt.datetime.now(dt.timezone.utc),
        "user": rows(User.__table__, User.id == user_id),
        "entries": rows(Entry.__table__, Entry.user_id == user_id),
        "entry_revisions": rows(EntryRevision.__table__, EntryRevision.entry_id.in_(entries)),
        "people": rows(people, people.c.user_id == user_id),
        "person_aliases": rows(aliases, aliases.c.user_id == user_id),
        "event_people": rows(event_people, event_people.c.event_id.in_(select(Event.id).where(Event.user_id == user_id))),
        "calls": rows(Call.__table__, Call.entry_id.in_(entries)),
    }
    for model in (
        UserAnchor, Mention, *FACT_MODELS.values(), Conflict, CalendarSuggestion, PendingCorrection, AuditLog,
    ):
        data[model.__tablename__] = rows(model.__table__, model.user_id == user_id)
    return jsonable_encoder(data)


def delete_everything(db: Session, user_id: uuid.UUID) -> list[str]:
    """The caller commits, then deletes the files returned. Calendar events are offered for deletion (R3)."""
    files = [
        name
        for row in db.execute(select(Entry.audio_path, Entry.image_path).where(Entry.user_id == user_id))
        for name in row
        if name
    ]
    live: dict[str, CalendarSuggestion] = {}
    gone: set[str] = set()
    for row in db.scalars(
        select(CalendarSuggestion)
        .where(CalendarSuggestion.user_id == user_id, CalendarSuggestion.calendar_event_id.is_not(None))
        .order_by(CalendarSuggestion.id)
    ):
        if row.action == "delete" and row.status == "created":
            gone.add(row.calendar_event_id)
        live[row.calendar_event_id] = row
    offers = [
        {
            "user_id": user_id,
            "entry_id": None,
            "source_fact_type": row.source_fact_type,
            "source_fact_id": row.source_fact_id,
            "action": "delete",
            "title": "Calendar event created by Recall",  # no content survives
            "start_date": row.start_date,
            "status": "suggested",
            "calendar_event_id": event_id,
        }
        for event_id, row in live.items()
        if event_id not in gone
    ]

    for model in (CalendarSuggestion, Conflict, PendingCorrection, AuditLog, Entry):
        db.execute(delete(model).where(model.user_id == user_id))
    db.execute(update(Person).where(Person.user_id == user_id).values(merged_into_id=None))
    db.execute(delete(Person).where(Person.user_id == user_id))
    db.execute(update(UserAnchor).where(UserAnchor.user_id == user_id).values(date=None))
    db.expire_all()
    db.add_all(CalendarSuggestion(**offer) for offer in offers)
    audit.record(db, user_id, "user", "data.deleted", "user", None)
    db.flush()
    return files


def remove_files(names: list[str]) -> None:
    folder = get_settings().upload_dir
    for name in names:
        try:
            (folder / name).unlink(missing_ok=True)
        except OSError:
            log.exception("could not delete an upload")
