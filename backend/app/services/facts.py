"""Facts and their versions (R4).

A change is always a new row that supersedes the old one. This is the only module that changes a fact's
values after extraction, so the history stays complete.
"""

import datetime as dt
import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy import ColumnElement, and_, select, update
from sqlalchemy.orm import Session, aliased

from app import schemas
from app.errors import Refused
from app.models import FACT_MODELS, Event, Person, Place
from app.services import audit

TYPE_OF = {model: name for name, model in FACT_MODELS.items()}
_NOT_COPIED = {"id", "status", "version", "supersedes_id", "change_reason", "created_at", "confirmed_at"}
_PERSON_FIELDS = ("person_id", "counterpart_person_id", "recommended_by_person_id")


def current(model) -> ColumnElement[bool]:
    """SPEC 5: current = confirmed and not superseded. Everything that answers or displays uses this.

    A pending or rejected successor does not hide the confirmed fact it would replace.
    """
    newer = aliased(model)
    replaced = (
        select(newer.id)
        .where(newer.supersedes_id == model.id, newer.status.in_(("confirmed", "superseded")))
        .exists()
    )
    return and_(model.status == "confirmed", ~replaced)


def key(fact) -> tuple[str, int]:
    return TYPE_OF[type(fact)], fact.id


def key_out(fact) -> dict:
    return {"type": TYPE_OF[type(fact)], "id": fact.id}


def of_entry(db: Session, entry_id: int, status: str) -> list:
    return [
        fact
        for model in FACT_MODELS.values()
        for fact in db.scalars(select(model).where(model.entry_id == entry_id, model.status == status).order_by(model.id))
    ]


def get_owned(db: Session, user_id: uuid.UUID, fact_type: str, fact_id: int, lock: bool = False):
    model = FACT_MODELS[fact_type]
    query = select(model).where(model.id == fact_id, model.user_id == user_id)
    if lock:
        # `of`: Postgres cannot lock the nullable side of the eager-loaded outer joins.
        query = query.with_for_update(of=model)
    fact = db.scalar(query)
    if not fact:
        raise Refused(404, f"That {fact_type.replace('_', ' ')} was not found")
    return fact


def lineage(db: Session, fact) -> list:
    """Every version of a fact, oldest first."""
    model, root, seen = type(fact), fact, {fact.id}
    while root.supersedes_id and (older := db.get(model, root.supersedes_id)) and older.id not in seen:
        root = older
        seen.add(older.id)
    found, frontier = {root.id: root}, [root.id]
    while frontier:
        children = db.scalars(select(model).where(model.supersedes_id.in_(frontier))).all()
        frontier = [child.id for child in children if child.id not in found]
        found.update((child.id, child) for child in children)
    return sorted(found.values(), key=lambda f: (f.version, f.id))


def latest(db: Session, fact):
    """The confirmed version that is in force now, or None."""
    return next((f for f in reversed(lineage(db, fact)) if f.status == "confirmed"), None)


def confirm(db: Session, fact, now: dt.datetime) -> list:
    """Confirm a pending fact. Returns the versions it replaced."""
    replaced = []
    if fact.supersedes_id:
        replaced = [old for old in lineage(db, fact) if old.id != fact.id and old.status == "confirmed"]
        for old in replaced:
            old.status = "superseded"
            if isinstance(old, Place):
                _repoint_place(db, old.id, fact.id)
    fact.status, fact.confirmed_at = "confirmed", now
    db.flush()
    return replaced


def snapshot(fact) -> dict:
    values = {c.key: getattr(fact, c.key) for c in fact.__table__.columns if c.key not in ("user_id", "created_at")}
    if isinstance(fact, Event):
        values["person_ids"] = sorted(person.id for person in fact.people)
    return values


def parse_changes(fact_type: str, changes: dict) -> dict:
    """Validate an edit: only editable fields, with the right types."""
    try:
        return schemas.EDIT_MODELS[fact_type].model_validate(changes).model_dump(exclude_unset=True)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "edit"
        raise Refused(422, f"{where}: {first['msg']}") from None


def check_references(db: Session, user_id: uuid.UUID, changes: dict) -> None:
    """An edit may only point at this user's own people and places."""
    people = set(changes.get("person_ids") or [])
    people |= {changes[name] for name in _PERSON_FIELDS if changes.get(name)}
    if people:
        known = db.scalars(
            select(Person.id).where(Person.id.in_(people), Person.user_id == user_id, Person.merged_into_id.is_(None))
        )
        if people - set(known):
            raise Refused(422, "That person was not found")
    if place_id := changes.get("place_id"):
        place = db.scalar(select(Place).where(Place.id == place_id, Place.user_id == user_id))
        if not place or place.status not in ("pending", "confirmed"):
            raise Refused(422, "That place was not found")


def check_date(month: int | None, day: int | None, year: int | None = None) -> None:
    if month and day:
        try:
            dt.date(year or 2000, month, day)  # 2000 is a leap year, so 29 February is allowed
        except ValueError:
            raise Refused(422, "That day does not exist in that month") from None


def value_of(fact, field: str) -> Any:
    if field == "person_ids":
        return sorted(person.id for person in fact.people)
    return getattr(fact, field)


def new_version(db: Session, fact, changes: dict, reason: str, actor: str = "user"):
    """Apply changes as a new version and supersede this one. Returns it unchanged if nothing differs."""

    def differs(field: str, value) -> bool:
        if field == "person_ids":
            return sorted(set(value)) != value_of(fact, field)
        return value_of(fact, field) != value

    changes = {field: value for field, value in changes.items() if differs(field, value)}
    if not changes:
        return fact
    check_references(db, fact.user_id, changes)

    model = type(fact)
    values = {c.key: getattr(fact, c.key) for c in model.__table__.columns if c.key not in _NOT_COPIED}
    people = list(fact.people) if model is Event else []
    for field, value in changes.items():
        if field == "person_ids":
            people = [db.get(Person, person_id) for person_id in dict.fromkeys(value)]
        else:
            values[field] = value
    for field, resolved in (("event_date", "date_resolved"), ("due_date", "date_resolved")):
        if field in changes and resolved in values:
            values[resolved] = values[field] is not None
            if values[field] is not None:
                values["date_phrase"] = None  # "last Tuesday" no longer describes a corrected date
    if "state" in changes:
        done = changes["state"] == "done"
        values["completed_at"] = dt.datetime.now(dt.timezone.utc) if done else None
        if not done:
            values["completed_by_entry_id"] = None
    if "month" in values:
        check_date(values["month"], values["day"], values["year"])
        if fact.status == "confirmed" and not (values["month"] and values["day"] and values["person_id"]):
            raise Refused(422, "An important date needs a person, a month and a day")

    before = snapshot(fact)
    new = model(
        **values,
        status=fact.status,
        version=max(f.version for f in lineage(db, fact)) + 1,
        supersedes_id=fact.id,
        change_reason=reason,
        confirmed_at=dt.datetime.now(dt.timezone.utc) if fact.status == "confirmed" else None,
    )
    if model is Event:
        new.people = people
    fact.status = "superseded"
    db.add(new)
    db.flush()
    if model is Place:
        _repoint_place(db, fact.id, new.id)
    db.refresh(new)  # relationships follow the new foreign keys
    audit.record(db, fact.user_id, actor, f"fact.{reason}", TYPE_OF[model], new.id, before, snapshot(new))
    return new


def _repoint_place(db: Session, old_id: int, new_id: int) -> None:
    """Events follow their place to its new version."""
    db.execute(
        update(Event).where(Event.place_id == old_id, Event.status.in_(("pending", "confirmed"))).values(place_id=new_id)
    )
