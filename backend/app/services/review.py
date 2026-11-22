"""Review and commit (SPEC 6.5). The only place pending facts become confirmed (R2)."""

import datetime as dt
import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import Entry, Event, ImportantDate, Mention, Person, PersonAlias, Place, ScreenshotItem, Wish
from app.schemas import CommitIn, MentionCandidates
from app.services import audit, facts, identity, ingest, suggestions
from app.services.dates import today
from app.services.history import happened

SNIPPET = 160
ROLE_FIELD = {"person": "person_id", "counterpart": "counterpart_person_id", "recommended_by": "recommended_by_person_id"}


@dataclass
class Resolved:
    mention: Mention
    candidates: MentionCandidates
    resolution: str
    person_id: int | None


def _edit_field(fact_type: str, role: str) -> str:
    return "person_ids" if fact_type == "event" else ROLE_FIELD[role]


def resolve_mentions(db: Session, entry: Entry) -> list[Resolved]:
    """Decide again from what is known now: another entry may have added this person since extraction."""
    mentions = db.scalars(select(Mention).where(Mention.entry_id == entry.id).order_by(Mention.id)).all()
    aliases = [identity.normalise_alias(mention.surface_text) for mention in mentions]
    places = db.scalars(select(Place.name).where(Place.entry_id == entry.id, Place.status == "pending"))
    context = identity.Context(frozenset(aliases), frozenset(name.casefold() for name in places))

    resolved = []
    for mention, alias in zip(mentions, aliases, strict=True):
        stored = MentionCandidates.model_validate(mention.candidates or {})
        decision = identity.decide(db, entry.user_id, mention.surface_text, stored.relation_hint, context)
        resolution, person_id = decision.resolution, decision.person_id
        if aliases.count(alias) > 1:
            resolution, person_id = "unresolved", None
        if mention.resolution == "user_confirmed" and mention.person_id:
            person = db.get(Person, mention.person_id)
            if person and not person.merged_into_id:
                resolution, person_id = "user_confirmed", person.id  # the user already decided
        stored.people = decision.candidates
        resolved.append(Resolved(mention, stored, resolution, person_id))
    return resolved


# ---------- GET /entries/{id}/review ----------


def build_review(db: Session, entry: Entry) -> dict:
    in_review = entry.status == "review"
    if in_review:
        resolved = resolve_mentions(db, entry)
    else:
        resolved = [
            Resolved(m, MentionCandidates.model_validate(m.candidates or {}), m.resolution, m.person_id)
            for m in entry.mentions
        ]
    pending = facts.of_entry(db, entry.id, "pending") if in_review else []

    resolutions = []
    for fact in pending:
        phrase = getattr(fact, "date_phrase", None)
        if isinstance(fact, Event):
            day = fact.event_date
        elif hasattr(fact, "due_date"):
            day = fact.due_date
        elif isinstance(fact, ScreenshotItem) and fact.category in suggestions.EVENT_CATEGORIES:
            day, phrase = fact.event_date, (fact.fields or {}).get("date_text")
        else:
            continue
        resolutions.append({**facts.key_out(fact), "phrase": phrase, "date": day, "resolved": day is not None})

    return {
        "entry": entry,
        "audio_url": f"/entries/{entry.id}/audio" if entry.audio_path else None,
        "image_url": f"/entries/{entry.id}/image" if entry.image_path else None,
        "mentions": [_mention_out(db, entry, item) for item in resolved],
        "date_resolutions": resolutions,
        "will_suggest": [facts.key_out(fact) for fact in pending if suggestions.qualifies(fact)],
        "diff": pending_diff(db, entry) if in_review else None,
    }


def _mention_out(db: Session, entry: Entry, item: Resolved) -> dict:
    people = []
    for candidate in item.candidates.people:
        seen = next((day for _, day, _ in happened(db, entry.user_id, candidate.person_id, today()) if day), None)
        snippet = db.scalar(
            select(Entry.raw_text)
            .join(Mention, Mention.entry_id == Entry.id)
            .where(Mention.person_id == candidate.person_id, Entry.id != entry.id, Entry.status == "committed")
            .order_by(Entry.recorded_at.desc(), Entry.id.desc())
            .limit(1)
        )
        people.append({**candidate.model_dump(), "last_seen": seen, "snippet": (snippet or "")[:SNIPPET] or None})
    mention = item.mention
    return {
        "id": mention.id,
        "entry_id": mention.entry_id,
        "surface_text": mention.surface_text,
        "source_span": mention.source_span,
        "person_id": item.person_id,
        "resolution": item.resolution,
        "score": item.candidates.people[0].score if item.candidates.people else None,
        "candidates": {**item.candidates.model_dump(), "people": people},
    }


def pending_diff(db: Session, entry: Entry) -> dict | None:
    """Only after an edit, and only until that edit is committed."""
    row = audit.latest(db, entry.user_id, "entry", entry.id, "entry.reextracted", "entry.committed")
    return row.after if row and row.action == "entry.reextracted" else None


# ---------- POST /entries/{id}/commit ----------


@dataclass
class Committed:
    entry: Entry
    confirmed: list
    retired: list  # versions that are no longer current


def commit_entry(db: Session, user_id: uuid.UUID, entry_id: int, body: CommitIn) -> Committed:
    """One transaction: the caller commits, and any refusal leaves nothing half done."""
    entry = db.scalar(select(Entry).where(Entry.id == entry_id, Entry.user_id == user_id).with_for_update())
    if not entry:
        raise Refused(404, "Entry not found")
    if entry.status != "review":
        raise Refused(409, "This entry is not waiting for review")

    pending = {facts.key(fact): fact for fact in facts.of_entry(db, entry.id, "pending")}
    rejected = {(item.type, item.id) for item in body.rejected}
    edits = {(item.type, item.id): facts.parse_changes(item.type, item.changes) for item in body.edits}
    if unknown := (rejected | edits.keys()) - pending.keys():
        fact_type, fact_id = min(unknown)
        raise Refused(422, f"{fact_type} {fact_id} is not waiting for review in this entry")
    if rejected & edits.keys() or len(edits) != len(body.edits):
        raise Refused(422, "Each fact can be edited once or rejected, not both")
    kept = {key: fact for key, fact in pending.items() if key not in rejected}

    for key in rejected:
        pending[key].status = "rejected"

    resolved = resolve_mentions(db, entry)
    _decide_people(db, entry, resolved, kept, edits, body.mention_decisions)
    _link_people(db, resolved, kept, edits, body.mention_decisions)
    db.flush()
    for fact in kept.values():
        db.expire(fact)  # fact.person follows the person_id that was just set

    kept = {key: facts.new_version(db, fact, edits.get(key, {}), "user_edit") for key, fact in kept.items()}
    for fact in kept.values():
        _check_complete(db, fact)

    diff = pending_diff(db, entry)
    now = dt.datetime.now(dt.timezone.utc)
    retired = []
    # Places first, so events already point at the version that is kept.
    for fact in sorted(kept.values(), key=lambda fact: not isinstance(fact, Place)):
        retired += facts.confirm(db, fact, now)
    keep = {(item.type, item.id) for item in body.keep}
    removed = {(item["type"], item["id"]) for item in (diff or {}).get("removed", [])}
    if keep - removed:
        raise Refused(422, "Only facts listed as removed can be kept")
    for fact_type, fact_id in removed - keep:
        if live := facts.latest(db, facts.get_owned(db, user_id, fact_type, fact_id)):
            live.status = "superseded"
            audit.record(db, user_id, "user", "fact.removed", fact_type, live.id, before=facts.snapshot(live))
            retired.append(live)

    confirmed = list(kept.values())
    rejected_places = [fact_id for fact_type, fact_id in rejected if fact_type == "place"]
    if rejected_places:
        db.execute(
            update(Event).where(Event.entry_id == entry.id, Event.place_id.in_(rejected_places)).values(place_id=None)
        )

    entry.status = "committed"
    audit.record(
        db,
        user_id,
        "user",
        "entry.committed",
        "entry",
        entry.id,
        after={
            "confirmed": [facts.key_out(fact) for fact in confirmed],
            "rejected": [{"type": t, "id": i} for t, i in sorted(rejected)],
        },
    )
    db.flush()
    return Committed(entry, confirmed, retired)


def _decide_people(db: Session, entry: Entry, resolved: list[Resolved], kept, edits, decisions) -> None:
    """Finalise every mention. "Confirm all" accepts auto links and new people, never an ambiguous name."""
    by_mention = {decision.mention_id: decision for decision in decisions}
    if len(by_mention) != len(decisions) or by_mention.keys() - {item.mention.id for item in resolved}:
        raise Refused(422, "Each name in this entry can be decided once")

    for item in resolved:
        mention, decision = item.mention, by_mention.get(item.mention.id)
        links = [link for link in item.candidates.facts if (link.type, link.id) in kept]
        open_links = [
            link for link in links if _edit_field(link.type, link.role) not in edits.get((link.type, link.id), {})
        ]
        explicit = decision is not None

        if decision and decision.action == "link":
            facts.check_references(db, entry.user_id, {"person_id": decision.person_id})
            resolution, person = "user_confirmed", db.get(Person, decision.person_id)
        elif decision and decision.action == "new":
            resolution = "new_person"
            person = _create_person(
                db, entry, mention, item, decision.display_name, decision.disambiguator, decision.relation
            )
        elif decision:  # ignore
            resolution, person = "unresolved", None
        elif item.resolution == "unresolved":
            if open_links:
                raise Refused(422, f'Choose who "{mention.surface_text}" is before confirming')
            resolution, person = "unresolved", None
        elif item.resolution == "new_person":
            if item.candidates.facts and not links:
                resolution, person = "unresolved", None  # everything about them was rejected
            elif item.candidates.facts and not open_links:
                resolution, person = "unresolved", None  # the edits already say who it is
            else:
                resolution = "new_person"
                person = _create_person(db, entry, mention, item)
        else:
            resolution, person = item.resolution, db.get(Person, item.person_id)

        mention.resolution, mention.person_id = resolution, person.id if person else None
        mention.candidates = item.candidates.model_dump()
        mention.score = item.candidates.people[0].score if item.candidates.people else None
        if person:
            _learn(db, person, mention.surface_text, item.candidates.relation_hint, explicit)
        db.flush()


def _create_person(
    db: Session,
    entry: Entry,
    mention: Mention,
    item: Resolved,
    name: str | None = None,
    disambiguator: str | None = None,
    relation: str | None = None,
) -> Person:
    shown = name or identity.spoken_name(mention.surface_text)
    relation = relation or item.candidates.relation_hint
    alias = identity.normalise_alias(shown)
    namesakes = db.scalars(
        select(Person)
        .join(PersonAlias)
        .where(Person.user_id == entry.user_id, Person.merged_into_id.is_(None), PersonAlias.alias_normalised == alias)
    ).all()
    if namesakes:
        # Two people with one name need a way to be told apart.
        disambiguator = disambiguator or relation
        taken = {(p.disambiguator or "").casefold() for p in namesakes}
        if not disambiguator or disambiguator.casefold() in taken:
            raise Refused(422, f'You already know a "{shown}". Add a short label to tell them apart')
    person = Person(user_id=entry.user_id, display_name=shown, disambiguator=disambiguator, relation=relation)
    if alias:
        source = "user" if name else "extraction"  # a name the user typed is an alias they registered
        person.aliases.append(PersonAlias(user_id=entry.user_id, alias_normalised=alias, source=source))
    db.add(person)
    db.flush()
    audit.record(db, entry.user_id, "user", "person.created", "person", person.id, after={"display_name": shown})
    return person


def _learn(db: Session, person: Person, surface: str, relation: str | None, explicit: bool) -> None:
    if not person.relation and identity.relation_words(relation):
        person.relation = relation
    alias = identity.normalise_alias(surface)
    # An initial only ever matches an alias the user registered on purpose.
    if identity.is_initials(surface) or any(known.alias_normalised == alias for known in person.aliases):
        return
    source = "user" if explicit else "extraction"
    person.aliases.append(PersonAlias(user_id=person.user_id, alias_normalised=alias, source=source))


def _link_people(db: Session, resolved: list[Resolved], kept: dict, edits: dict, decisions) -> None:
    """Point each kept fact at the people its names turned out to be."""
    claimed = {(d.mention_id, key.type, key.id) for d in decisions if d.action != "ignore" for key in d.facts}
    namers: dict[tuple, list] = defaultdict(list)
    for item in resolved:
        for link in item.candidates.facts:
            if (link.type, link.id) in kept:
                namers[(link.type, link.id, link.role, identity.normalise_alias(item.mention.surface_text))].append(
                    (item.mention, link.shared)
                )

    chosen: dict[tuple, list[int]] = defaultdict(list)
    for (fact_type, fact_id, role, _), named in namers.items():
        if _edit_field(fact_type, role) in edits.get((fact_type, fact_id), {}):
            continue
        claims = [mention for mention, _ in named if (mention.id, fact_type, fact_id) in claimed]
        mentions = claims or [mention for mention, _ in named]
        people = list(dict.fromkeys(mention.person_id for mention in mentions if mention.person_id))
        if len(people) > 1 and (not claims or fact_type != "event"):
            names = named[0][0].surface_text
            raise Refused(422, f'Choose which "{names}" the {fact_type.replace("_", " ")} is about')
        chosen[(fact_type, fact_id, role)] += people

    for (fact_type, fact_id, role), people in chosen.items():
        fact = kept[(fact_type, fact_id)]
        unique = list(dict.fromkeys(people))
        if fact_type == "event":
            fact.people = [db.get(Person, person_id) for person_id in unique]
            continue
        setattr(fact, ROLE_FIELD[role], None)
        if unique:
            ingest.link(db, fact, role, unique[0])


def _check_complete(db: Session, fact) -> None:
    if isinstance(fact, Wish) and not fact.person_id:
        raise Refused(422, f'Say who wants "{fact.item}", or reject that wish')
    if isinstance(fact, ImportantDate):
        if not (fact.person_id and fact.month and fact.day):
            raise Refused(422, f"The {fact.kind} needs a person, a month and a day. Edit it or reject it")
        facts.check_date(fact.month, fact.day, fact.year)
