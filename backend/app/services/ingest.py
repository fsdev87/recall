"""Capture pipeline (SPEC 6.1 to 6.4): transcribe -> extract -> resolve in code -> pending facts -> review.

Nothing here confirms a fact, creates a person or goes near the calendar. That takes the user (R2, R3, R5).
Each stage commits before the next network call, so a failure never loses the audio or the text.
"""

import logging
import re
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Commitment, Entry, Event, ImportantDate, Mention, Person, Place, UserAnchor, Wish
from app.schemas import Extraction, MentionCandidates
from app.services import audit, dates, embed, extract, identity, romanise, storage, transcribe

log = logging.getLogger("recall.ingest")

# SPEC 6.2 names the English hedges as tentative, so code enforces them, plus their Roman Urdu equivalent.
_HEDGE = re.compile(r"\b(?:might|maybe|probably|shayad|inshallah if)\b", re.IGNORECASE)


class Use(NamedTuple):
    """A fact that names a person."""

    surface: str
    fact_type: str
    role: str
    fact: object


def process_entry(db: Session, entry: Entry) -> None:
    """Run the pipeline on a committed `processing` entry. Sets its status instead of raising."""
    entry_id, user_id, recorded_at = entry.id, entry.user_id, entry.recorded_at
    raw_text = entry.raw_text
    try:
        if raw_text is None:
            with storage.as_file(db, entry.audio_path) as audio:
                transcript = transcribe.transcribe(audio, entry_id)
            raw_text = transcript.replace("\x00", "")  # Postgres text cannot hold NUL
            entry.raw_text = raw_text
            db.commit()
        if not raw_text:
            entry.status = "failed"  # silence
            db.commit()
            return

        romanised = romanise.romanise(raw_text, entry_id)  # D96: Urdu or Hindi script → Roman Urdu
        if romanised != raw_text:
            audit.record(db, user_id, "system", "entry.romanised", "entry", entry_id,
                         before={"raw_text": raw_text}, after={"prompt_version": romanise.PROMPT_VERSION})
            entry.raw_text = raw_text = romanised
            db.commit()

        entry.prompt_version = extract.PROMPT_VERSION
        entry.model = get_settings().gemini_model
        db.commit()

        proposed = extract.extract(raw_text, entry_id)
        store_candidates(db, entry, proposed, raw_text, recorded_at)
        # The only copy of time phrases and status_updates, which commit needs (SPEC 6.5).
        audit.record(db, user_id, "system", "entry.extracted", "entry", entry_id, after=proposed.model_dump(mode="json"))
        entry.status = "review"
        db.commit()
    except extract.InvalidExtraction as error:
        db.rollback()
        outputs = [output.replace("\x00", "") for output in error.raw_outputs]
        audit.record(db, user_id, "system", "entry.extraction_failed", "entry", entry_id, after={"raw_outputs": outputs})
        entry.status = "failed"
        db.commit()
    except Exception:
        log.exception("entry %s failed", entry_id)
        db.rollback()
        entry.status = "failed"
        db.commit()

    if raw_text:
        embed_entry(db, entry, raw_text, entry_id)


def _sentence_around(text: str, span: str) -> str:
    return next((s for s in re.split(r"(?<=[.!?])\s+", text) if span in s), span)


def event_modality(modality: str, span: str) -> str:
    return "tentative" if modality == "planned" and _HEDGE.search(span) else modality


def event_direction(modality: str, span: str, raw_text: str) -> str:
    if modality == "happened":
        return "past"
    if modality == "cancelled":
        return dates.infer_direction(span, _sentence_around(raw_text, span))
    return "future"


def store_candidates(
    db: Session, entry: Entry, proposed: Extraction, raw_text: str, recorded_at, reason: str = "extraction"
) -> list[Use]:
    """Insert pending facts and one mention per named person. Returns who each fact names."""
    common = {"user_id": entry.user_id, "entry_id": entry.id, "status": "pending", "change_reason": reason}
    anchors = db.scalars(select(UserAnchor).where(UserAnchor.user_id == entry.user_id)).all()
    uses: list[Use] = []

    def use(surface: str | None, fact_type: str, role: str, fact) -> None:
        if surface and identity.is_name(surface):
            uses.append(Use(surface, fact_type, role, fact))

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

        modality = event_modality(item.modality, item.source_span)
        prefer = event_direction(modality, item.source_span, raw_text)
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
        prefer = "past" if re.search(r"\b(?:was|yesterday|thi|tha)\b", item.source_span, re.IGNORECASE) else "future"
        month, day, year = dates.resolve_month_day(item.date_phrase, recorded_at, prefer) or (None, None, None)
        important = ImportantDate(
            **common, source_span=item.source_span, kind=item.kind, month=month, day=day, year=year
        )
        db.add(important)
        use(item.person, "important_date", "person", important)

    db.flush()  # facts need ids before mentions can point at them
    _store_mentions(db, entry, proposed, uses, frozenset(places))
    db.flush()
    return uses


class _Named(NamedTuple):
    surface: str
    span: str
    relation: str | None


def _people_named(proposed: Extraction, uses: list[Use]) -> dict[str, list[_Named]]:
    """The distinct people an entry names, by normalised name. Two entries under one name = two people."""
    found: dict[str, dict[str, _Named]] = {}
    for item in proposed.mentions:
        if identity.is_name(item.surface_text):
            variants = found.setdefault(identity.normalise_alias(item.surface_text), {})
            key = (item.relation_hint or "").casefold().strip()
            variants.setdefault(key, _Named(item.surface_text, item.source_span, item.relation_hint))
    for variants in found.values():
        if len(variants) == 2 and "" in variants:
            other = next(named for key, named in variants.items() if key)
            # "Hamza ... my cousin Hamza" is one person. "Hamza bhai ... my cousin Hamza" may be two.
            if other.surface.casefold() == variants[""].surface.casefold():
                del variants[""]
    for use in uses:
        alias = identity.normalise_alias(use.surface)
        found.setdefault(alias, {"": _Named(use.surface, use.fact.source_span, None)})
    return {alias: list(variants.values()) for alias, variants in found.items()}


def _subjects(use: Use, variants: list[_Named]) -> list[_Named]:
    """Which of the same-name people this fact is about, if the words make it clear. Else all of them."""
    if len(variants) == 1:
        return variants
    for matches in (
        [v for v in variants if v.surface == use.surface],
        [v for v in variants if v.span != v.surface and v.span.casefold() in use.fact.source_span.casefold()],
    ):
        if len(matches) == 1:
            return matches
    return variants


def _store_mentions(db: Session, entry: Entry, proposed: Extraction, uses: list[Use], places: frozenset) -> None:
    people = _people_named(proposed, uses)
    context = identity.Context(frozenset(people), places)

    for alias, variants in people.items():
        using = [(use, _subjects(use, variants)) for use in uses if identity.normalise_alias(use.surface) == alias]
        for named in variants:
            decision = identity.decide(db, entry.user_id, named.surface, named.relation, context)
            if len(variants) > 1:
                # Two people with one name in one entry: the user says who is who (R5).
                decision.resolution, decision.person_id = "unresolved", None
            links = {}
            for use, about in using:
                if named in about:
                    links[(use.fact_type, use.fact.id, use.role)] = {
                        "type": use.fact_type, "id": use.fact.id, "role": use.role, "shared": len(about) > 1,
                    }
            candidates = MentionCandidates(
                people=decision.candidates, facts=list(links.values()), relation_hint=named.relation
            )
            db.add(
                Mention(
                    user_id=entry.user_id,
                    entry_id=entry.id,
                    surface_text=named.surface,
                    source_span=named.span,
                    person_id=decision.person_id,
                    resolution=decision.resolution,
                    candidates=candidates.model_dump(),
                    score=decision.candidates[0].score if decision.candidates else None,
                )
            )
            if decision.person_id:
                for use, _ in using:
                    link(db, use.fact, use.role, decision.person_id)


def link(db: Session, fact, role: str, person_id: int) -> None:
    if isinstance(fact, Event):
        if all(person.id != person_id for person in fact.people):
            fact.people.append(db.get(Person, person_id))
    else:
        setattr(fact, f"{role}_person_id" if role != "person" else "person_id", person_id)


def embed_entry(db: Session, entry: Entry, raw_text: str, entry_id: int) -> None:
    try:
        vector = embed.get_embedder().embed_document(raw_text, entry_id)
        entry.embedding = vector
        db.commit()
    except Exception:
        log.exception("entry %s saved without an embedding", entry_id)
        db.rollback()
