"""Conflict detection (SPEC 6.6). Code finds them. It never picks a side (R6)."""

import datetime as dt
import logging
import uuid

from rapidfuzz import fuzz
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import FACT_MODELS, Commitment, Conflict, Entry, Event, ImportantDate
from app.services import embed, facts
from app.services.dates import local_date

log = logging.getLogger("recall.conflicts")
SIMILAR = 0.8
DAYS_APART = 7


def differing_field(db: Session, new, old) -> str | None:
    """The field two facts disagree on, judged on structure alone. Wording is checked separately."""
    if isinstance(new, ImportantDate):
        if (new.person_id, new.kind) != (old.person_id, old.kind) or not new.person_id:
            return None
        if new.month != old.month:
            return "month"
        return "day" if new.day != old.day else None

    if isinstance(new, Event):
        people = {person.id for person in new.people}
        if not people or people != {person.id for person in old.people}:
            return None
        if "cancelled" in (new.modality, old.modality) or not (new.event_date and old.event_date):
            return None
        if abs((new.event_date - old.event_date).days) > DAYS_APART:
            return None
        if new.event_date != old.event_date:
            # Two notes each written on the day of its own meeting are two meetings.
            return None if _logged_that_day(db, new) and _logged_that_day(db, old) else "event_date"
        if new.event_time and old.event_time and new.event_time != old.event_time:
            return "event_time"
        return None

    if isinstance(new, Commitment):
        if (new.direction, new.counterpart_person_id) != (old.direction, old.counterpart_person_id):
            return None
        return "state" if {new.state, old.state} == {"open", "done"} else None
    return None


def _logged_that_day(db: Session, event: Event) -> bool:
    recorded_at = db.scalar(select(Entry.recorded_at).where(Entry.id == event.entry_id))
    return event.modality == "happened" and bool(recorded_at) and local_date(recorded_at) == event.event_date


def similar(first: str, second: str, vectors: dict[str, list[float] | None]) -> bool:
    if first.casefold() == second.casefold():
        return True
    for text in (first, second):
        if text not in vectors:
            try:
                vectors[text] = embed.get_embedder().embed_document(text)
            except Exception:
                log.exception("conflict check fell back to word overlap")
                vectors[text] = None
    a, b = vectors[first], vectors[second]
    if a and b:
        return sum(x * y for x, y in zip(a, b, strict=True)) >= SIMILAR  # both are unit vectors
    return fuzz.token_set_ratio(first.casefold(), second.casefold()) >= SIMILAR * 100


def detect(db: Session, user_id: uuid.UUID, changed: list) -> list[Conflict]:
    """Compare these current facts with the user's other current facts."""
    found, vectors = [], {}
    for new in changed:
        if not isinstance(new, (ImportantDate, Event, Commitment)) or new.status != "confirmed":
            continue
        model, new_lineage = type(new), [version.id for version in facts.lineage(db, new)]
        others = db.scalars(select(model).where(model.user_id == user_id, model.id != new.id, facts.current(model)))
        for old in others.all():
            if old.id in new_lineage or not (field := differing_field(db, new, old)):
                continue
            if not isinstance(new, ImportantDate) and not similar(new.description, old.description, vectors):
                continue
            fact_type, old_lineage = facts.TYPE_OF[model], [version.id for version in facts.lineage(db, old)]
            if _known(db, user_id, fact_type, field, new_lineage, old_lineage):
                continue
            row = Conflict(
                user_id=user_id, fact_type=fact_type, fact_a_id=old.id, fact_b_id=new.id, field=field, status="open"
            )
            db.add(row)
            db.flush()
            found.append(row)
    return found


def _known(db: Session, user_id, fact_type: str, field: str, first: list[int], second: list[int]) -> bool:
    """Already open, or already answered by the user as "both valid"."""
    rows = db.scalars(
        select(Conflict).where(
            Conflict.user_id == user_id,
            Conflict.fact_type == fact_type,
            or_(Conflict.status == "open", Conflict.resolution == "both_valid"),
        )
    )
    for row in rows:
        pair = (row.fact_a_id, row.fact_b_id)
        if (pair[0] in first and pair[1] in second) or (pair[1] in first and pair[0] in second):
            if row.status == "open" or row.field == field:
                return True
    return False


def follow(db: Session, fact) -> None:
    """Open conflicts follow a fact to its new version, and close once the disagreement is gone."""
    versions = facts.lineage(db, fact)
    ids = [version.id for version in versions]
    live = next((f for f in reversed(versions) if f.status == "confirmed"), None)
    model = type(fact)
    rows = db.scalars(
        select(Conflict).where(
            Conflict.user_id == fact.user_id,
            Conflict.fact_type == facts.TYPE_OF[model],
            Conflict.status == "open",
            or_(Conflict.fact_a_id.in_(ids), Conflict.fact_b_id.in_(ids)),
        )
    ).all()
    for row in rows:
        side = "a" if row.fact_a_id in ids else "b"
        if live is None:
            close(row, "b" if side == "a" else "a")
            continue
        setattr(row, f"fact_{side}_id", live.id)
        other = db.get(model, row.fact_b_id if side == "a" else row.fact_a_id)
        if other is None or other.status != "confirmed" or not differing_field(db, live, other):
            close(row, "edited")
    db.flush()


def close(row: Conflict, resolution: str) -> None:
    row.status, row.resolution = "resolved", resolution
    row.resolved_at = dt.datetime.now(dt.timezone.utc)


def sides(db: Session, row: Conflict) -> tuple:
    model = FACT_MODELS[row.fact_type]
    return db.get(model, row.fact_a_id), db.get(model, row.fact_b_id)
