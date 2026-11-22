"""The entry pipeline: transcribe -> extract -> resolve in code -> store -> embed -> calendar.

Each stage commits before the next network call, so a slow provider never holds a transaction
open and a failure never loses the audio or the transcript.
"""

import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Birthday, Entry, Event, Place, Promise, Wish
from app.schemas import Extraction
from app.services import calendar, dates, embed, extract, people, transcribe

log = logging.getLogger("recall.ingest")


def process_entry(db: Session, entry: Entry) -> None:
    """Run the pipeline on a committed, pending entry. Sets its status instead of raising."""
    entry_id, recorded_at = entry.id, entry.recorded_at
    transcript = entry.transcript
    try:
        if transcript is None:
            transcript = transcribe.transcribe(get_settings().upload_dir / entry.audio_path, entry_id)
            entry.transcript = transcript.replace("\x00", "")  # Postgres text cannot hold NUL
            db.commit()
            transcript = entry.transcript
        if not transcript:
            entry.status = "needs_review"  # silence
            db.commit()
            return

        entry.prompt_version = extract.PROMPT_VERSION
        entry.model = get_settings().gemini_model
        db.commit()

        proposed = extract.extract(transcript, entry_id)
        complete = proposed is not None and store_facts(db, entry, proposed, transcript, recorded_at)
        entry.status = "done" if complete else "needs_review"
        db.commit()
    except Exception:
        log.exception("entry %s failed", entry_id)
        db.rollback()
        entry.status = "failed"
        db.commit()

    if transcript:
        _embed(db, entry, transcript, entry_id)
        _sync_calendar(db, entry_id)


def _sentence_around(transcript: str, span: str) -> str:
    return next((s for s in re.split(r"(?<=[.!?])\s+", transcript) if span in s), span)


def store_facts(db: Session, entry: Entry, proposed: Extraction, transcript: str, recorded_at) -> bool:
    """Insert the facts. Returns False if something needs a person to look at it."""
    common = {"user_id": entry.user_id, "entry_id": entry.id}
    people.lock_user(db, entry.user_id)

    def person(name: str | None):
        return people.resolve_person(db, entry.user_id, name)

    for mention in proposed.people_mentioned:
        person(mention.name)

    places: dict[str, Place] = {}
    for item in proposed.places:
        recommender = person(item.recommended_by)
        place = Place(
            **common,
            source_span=item.source_span,
            name=item.name,
            note=item.note,
            recommended_by_person_id=recommender.id if recommender else None,
        )
        db.add(place)
        places[item.name.casefold()] = place

    for item in proposed.events:
        place = None
        if name := (item.place or "").strip():
            if name.casefold() not in places:
                places[name.casefold()] = Place(**common, source_span=item.source_span, name=name)
            place = places[name.casefold()]
        prefer = dates.infer_direction(item.source_span, _sentence_around(transcript, item.source_span))
        attendees = {p.id: p for p in map(person, item.people) if p}
        db.add(
            Event(
                **common,
                source_span=item.source_span,
                description=item.description,
                date_phrase=item.date_phrase,
                event_date=dates.resolve_date(item.date_phrase, recorded_at, prefer),
                place=place,
                people=list(attendees.values()),
            )
        )

    for item in proposed.promises:
        to_person = person(item.to_person)
        db.add(
            Promise(
                **common,
                source_span=item.source_span,
                description=item.description,
                date_phrase=item.date_phrase,
                due_date=dates.resolve_date(item.date_phrase, recorded_at, "future"),
                to_person_id=to_person.id if to_person else None,
            )
        )

    complete = True
    for item in proposed.wishes:
        if who := person(item.person):
            db.add(Wish(**common, source_span=item.source_span, person_id=who.id, item=item.item))
        else:
            complete = False

    for item in proposed.birthdays:
        who = person(item.person)
        prefer = "past" if re.search(r"\b(?:was|yesterday)\b", item.source_span, re.I) else "future"
        resolved = dates.resolve_birthday(item.date_phrase, recorded_at, prefer)
        if not who or not resolved:
            complete = False
            continue
        month, day = resolved
        existing = db.scalar(select(Birthday).where(Birthday.person_id == who.id))
        if existing is None:
            db.add(Birthday(**common, source_span=item.source_span, person_id=who.id, month=month, day=day))
        elif (existing.month, existing.day) != (month, day):
            # One birthday per person, so a different date is a correction: the newer recording wins.
            previous = db.get(Entry, existing.entry_id)
            if previous.recorded_at <= recorded_at:
                existing.month, existing.day = month, day
                existing.entry_id, existing.source_span = entry.id, item.source_span
            else:
                complete = False
        db.flush()

    db.flush()
    return complete


def _embed(db: Session, entry: Entry, transcript: str, entry_id: int) -> None:
    try:
        vector = embed.get_embedder().embed_document(transcript, entry_id)
        entry.embedding = vector
        db.commit()
    except Exception:
        log.exception("entry %s saved without an embedding", entry_id)
        db.rollback()


def _sync_calendar(db: Session, entry_id: int) -> None:
    if not calendar.is_configured():
        return
    facts = [
        *db.scalars(select(Birthday).where(Birthday.entry_id == entry_id)),
        *db.scalars(select(Promise).where(Promise.entry_id == entry_id, Promise.due_date.is_not(None))),
    ]
    for fact in facts:
        try:
            fact.calendar_event_id = calendar.create_event(fact, entry_id)
            db.commit()
        except Exception:
            log.exception("calendar sync failed for %s %s", fact.__tablename__, fact.id)
            db.rollback()
