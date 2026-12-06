"""Screenshots (SPEC 6.8): pending fields for review, then one planned event once the user confirms."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Entry, Event, Place, ScreenshotItem, UserAnchor
from app.services import audit, dates, facts, ingest, storage, vision
from app.services.suggestions import EVENT_CATEGORIES

log = logging.getLogger("recall.screenshots")
EVENT_NAMES = {"event_poster": "Event", "invitation": "Invitation", "ticket": "Ticketed event"}


def process(db: Session, entry: Entry) -> None:
    """Sets the entry's status instead of raising, like ingest.process_entry."""
    entry_id, user_id, recorded_at = entry.id, entry.user_id, entry.recorded_at
    image_name = entry.image_path
    text = ""
    try:
        with storage.as_file(db, image_name) as path:
            db.rollback()  # no connection is held during the model call
            reading = vision.read(path, entry_id)
        found, text = reading.fields, reading.text

        is_event = found.category in EVENT_CATEGORIES
        anchors = db.scalars(select(UserAnchor).where(UserAnchor.user_id == user_id)).all()
        when = dates.resolve_printed(found.date_text if is_event else None, recorded_at, anchors)
        at = dates.resolve_printed_time(found.time_text) if is_event else None

        entry.raw_text = text
        entry.model, entry.prompt_version = get_settings().gemini_model, reading.prompt_version
        item = ScreenshotItem(
            user_id=user_id,
            entry_id=entry_id,
            source_span=(found.title or text[:200] or found.category).replace("\x00", ""),
            status="pending",
            change_reason="extraction",
            category=found.category,
            title=found.title,
            event_date=when.date,
            event_time=at,
            venue=found.venue,
            fields={
                "date_text": found.date_text,
                "time_text": found.time_text,
                "other_text": found.other_text,
                "confidence": found.confidence,
                "engine": reading.engine,
            },
        )
        db.add(item)
        db.flush()
        audit.record(db, user_id, "system", "entry.extracted", "entry", entry_id, after=found.model_dump())
        entry.status = "review"
        db.commit()
    except Exception:
        log.exception("screenshot entry %s failed", entry_id)
        db.rollback()
        entry.status = "failed"
        db.commit()
        return
    if text:
        ingest.embed_entry(db, entry, text, entry_id)


def confirm_event(db: Session, item: ScreenshotItem) -> list:
    """The event (and place) of a confirmed poster, invitation or ticket."""
    if item.category not in EVENT_CATEGORIES:
        return []
    common = {
        "user_id": item.user_id,
        "entry_id": item.entry_id,
        "source_span": item.source_span,
        "status": "confirmed",
        "confirmed_at": item.confirmed_at,
        "change_reason": "extraction",
    }
    place = Place(**common, name=item.venue) if item.venue else None
    if place:
        db.add(place)
        db.flush()
    event = Event(
        **common,
        description=item.title or EVENT_NAMES[item.category],
        event_type="occasion",
        modality="planned",
        event_date=item.event_date,
        event_time=item.event_time,
        date_phrase=None if item.event_date else item.fields.get("date_text"),
        date_resolved=item.event_date is not None,
        place=place,
    )
    db.add(event)
    db.flush()
    item.fields = {**item.fields, "event_id": event.id}
    db.flush()
    return [place, event] if place else [event]


# ---------- Keeping the screenshot and its event the same after an edit ----------


def event_of(db: Session, item: ScreenshotItem) -> Event | None:
    event_id = (item.fields or {}).get("event_id")
    start = db.get(Event, event_id) if event_id else None
    if start is None or start.entry_id != item.entry_id:
        return None
    return facts.latest(db, start)


def item_of(db: Session, event: Event) -> ScreenshotItem | None:
    items = db.scalars(
        select(ScreenshotItem).where(ScreenshotItem.entry_id == event.entry_id, facts.current(ScreenshotItem))
    ).all()
    versions = {version.id for version in facts.lineage(db, event)}
    return next((item for item in items if (item.fields or {}).get("event_id") in versions), None)


def event_changes(db: Session, item: ScreenshotItem, event: Event) -> tuple[dict, Place | None, dict]:
    """(changes to the event, its place, changes to that place)"""
    changes = {
        "description": item.title or EVENT_NAMES.get(item.category, "Event"),
        "event_date": item.event_date,
        "event_time": item.event_time,
    }
    place = facts.latest(db, event.place) if event.place else None
    if place and item.venue:
        return changes, place, {"name": item.venue}
    if item.venue:
        place = Place(
            user_id=item.user_id,
            entry_id=item.entry_id,
            source_span=item.source_span,
            status="confirmed",
            confirmed_at=item.confirmed_at,
            change_reason="user_edit",
            name=item.venue,
        )
        db.add(place)
        db.flush()
        changes["place_id"] = place.id
    elif event.place_id:
        changes["place_id"] = None
    return changes, None, {}


def item_changes(event: Event) -> dict:
    place = event.place if event.place and event.place.status == "confirmed" else None
    return {
        "title": event.description,
        "event_date": event.event_date,
        "event_time": event.event_time,
        "venue": place.name if place else None,
    }
