"""Capture pipeline (SPEC 6.1 to 6.4): transcribe -> extract -> resolve in code -> pending facts -> review.

Nothing here confirms a fact, creates a person or goes near the calendar. That takes the user (R2, R3, R5).
Each stage commits before the next network call, so a failure never loses the audio or the text.
"""

import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuditLog, Commitment, Entry, Event, ImportantDate, Mention, Person, Place, UserAnchor, Wish
from app.schemas import Extraction, MentionCandidates
from app.services import dates, embed, extract, identity, transcribe

log = logging.getLogger("recall.ingest")

# SPEC 6.2 names these as tentative, so code enforces it.
_HEDGE = re.compile(r"\b(?:might|maybe|probably|inshallah if)\b", re.IGNORECASE)


def process_entry(db: Session, entry: Entry) -> None:
    """Run the pipeline on a committed `processing` entry. Sets its status instead of raising."""
    entry_id, user_id, recorded_at = entry.id, entry.user_id, entry.recorded_at
    raw_text = entry.raw_text
    try:
        if raw_text is None:
            transcript = transcribe.transcribe(get_settings().upload_dir / entry.audio_path, entry_id)
            raw_text = transcript.replace("\x00", "")  # Postgres text cannot hold NUL
            entry.raw_text = raw_text
            db.commit()
        if not raw_text:
            entry.status = "failed"  # silence
            db.commit()
            return

        entry.prompt_version = extract.PROMPT_VERSION
        entry.model = get_settings().gemini_model
        db.commit()

        proposed = extract.extract(raw_text, entry_id)
        store_candidates(db, entry, proposed, raw_text, recorded_at)
        # The only copy of time phrases and status_updates, which commit needs (SPEC 6.5).
        _audit(db, user_id, entry_id, "entry.extracted", proposed.model_dump(mode="json"))
        entry.status = "review"
        db.commit()
    except extract.InvalidExtraction as error:
        db.rollback()
        outputs = [output.replace("\x00", "") for output in error.raw_outputs]
        _audit(db, user_id, entry_id, "entry.extraction_failed", {"raw_outputs": outputs})
        entry.status = "failed"
        db.commit()
    except Exception:
        log.exception("entry %s failed", entry_id)
        db.rollback()
        entry.status = "failed"
        db.commit()

    if raw_text:
        _embed(db, entry, raw_text, entry_id)


def _audit(db: Session, user_id, entry_id: int, action: str, after: dict) -> None:
    db.add(
        AuditLog(
            user_id=user_id, actor="system", action=action, target_type="entry", target_id=entry_id, after=after
        )
    )


def _sentence_around(text: str, span: str) -> str:
    return next((s for s in re.split(r"(?<=[.!?])\s+", text) if span in s), span)


def store_candidates(db: Session, entry: Entry, proposed: Extraction, raw_text: str, recorded_at) -> None:
    """Insert pending facts and one mention per named person."""
    common = {"user_id": entry.user_id, "entry_id": entry.id, "status": "pending", "change_reason": "extraction"}
    anchors = db.scalars(select(UserAnchor).where(UserAnchor.user_id == entry.user_id)).all()
    uses: list[tuple[str, str, str, object]] = []  # (surface name, fact type, role, fact)

    def use(surface: str | None, fact_type: str, role: str, fact) -> None:
        if surface and identity.is_name(surface):
            uses.append((surface, fact_type, role, fact))

    places: dict[str, Place] = {}
    for item in proposed.places:
        place = Place(
            **common, source_span=item.source_span, name=item.name, place_type=item.place_type, note=item.note
        )
        db.add(place)
        places[item.name.casefold()] = place
        use(item.recommended_by, "place", "recommended_by", place)

    for item in proposed.events:
        place = None
        if name := (item.place or "").strip():
            if name.casefold() not in places:
                places[name.casefold()] = Place(**common, source_span=item.source_span, name=name)
            place = places[name.casefold()]

        modality = item.modality
        if modality == "planned" and _HEDGE.search(item.source_span):
            modality = "tentative"
        if modality == "happened":
            prefer = "past"
        elif modality == "cancelled":
            prefer = dates.infer_direction(item.source_span, _sentence_around(raw_text, item.source_span))
        else:
            prefer = "future"
        when = dates.resolve(item.date_phrase, recorded_at, prefer, anchors, item.time_phrase)
        event = Event(
            **common,
            source_span=item.source_span,
            description=item.description,
            event_type=item.event_type,
            modality=modality,
            date_phrase=item.date_phrase,
            event_date=when.date,
            event_time=when.time,
            date_resolved=when.resolved,
            place=place,
        )
        db.add(event)
        for surface in item.people:
            use(surface, "event", "person", event)

    for item in proposed.commitments:
        due = dates.resolve(item.date_phrase, recorded_at, "future", anchors)
        commitment = Commitment(
            **common,
            source_span=item.source_span,
            description=item.description,
            direction=item.direction,
            date_phrase=item.date_phrase,
            due_date=due.date,
            date_resolved=due.resolved,
        )
        db.add(commitment)
        use(item.counterpart, "commitment", "counterpart", commitment)

    for item in proposed.wishes:
        wish = Wish(**common, source_span=item.source_span, item=item.item)
        db.add(wish)
        use(item.person, "wish", "person", wish)

    for item in proposed.important_dates:
        prefer = "past" if re.search(r"\b(?:was|yesterday)\b", item.source_span, re.IGNORECASE) else "future"
        month, day, year = dates.resolve_month_day(item.date_phrase, recorded_at, prefer) or (None, None, None)
        important = ImportantDate(
            **common, source_span=item.source_span, kind=item.kind, month=month, day=day, year=year
        )
        db.add(important)
        use(item.person, "important_date", "person", important)

    db.flush()  # facts need ids before mentions can point at them
    _store_mentions(db, entry, proposed, uses)
    db.flush()


def _store_mentions(db: Session, entry: Entry, proposed: Extraction, uses: list) -> None:
    names: dict[str, dict[str, tuple[str, str, str | None]]] = {}  # alias -> relation -> (surface, span, relation)
    for item in proposed.mentions:
        if identity.is_name(item.surface_text):
            variants = names.setdefault(identity.normalise_alias(item.surface_text), {})
            key = (item.relation_hint or "").casefold().strip()
            variants.setdefault(key, (item.surface_text, item.source_span, item.relation_hint))
    for variants in names.values():
        if len(variants) == 2 and "" in variants:
            del variants[""]  # "Hamza ... my cousin Hamza" is one person
    for surface, _, _, fact in uses:
        names.setdefault(identity.normalise_alias(surface), {"": (surface, fact.source_span, None)})

    for alias, variants in names.items():
        using = [(t, role, fact) for s, t, role, fact in uses if identity.normalise_alias(s) == alias]
        for surface, span, relation in variants.values():
            decision = identity.decide(db, entry.user_id, surface, relation)
            if len(variants) > 1:
                # Two people with one name in one entry: code cannot tell which facts are whose (R5).
                decision.resolution, decision.person_id = "unresolved", None
            links = [{"type": t, "id": fact.id, "role": role} for t, role, fact in using]
            db.add(
                Mention(
                    user_id=entry.user_id,
                    entry_id=entry.id,
                    surface_text=surface,
                    source_span=span,
                    person_id=decision.person_id,
                    resolution=decision.resolution,
                    candidates=MentionCandidates(people=decision.candidates, facts=links).model_dump(),
                    score=decision.candidates[0].score if decision.candidates else None,
                )
            )
            if decision.person_id:
                for _, role, fact in using:
                    _link(db, fact, role, decision.person_id)


def _link(db: Session, fact, role: str, person_id: int) -> None:
    if isinstance(fact, Event):
        if all(person.id != person_id for person in fact.people):
            fact.people.append(db.get(Person, person_id))
    else:
        setattr(fact, f"{role}_person_id" if role != "person" else "person_id", person_id)


def _embed(db: Session, entry: Entry, raw_text: str, entry_id: int) -> None:
    try:
        vector = embed.get_embedder().embed_document(raw_text, entry_id)
        entry.embedding = vector
        db.commit()
    except Exception:
        log.exception("entry %s saved without an embedding", entry_id)
        db.rollback()
