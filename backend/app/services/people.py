"""Person edits, merge and split (SPEC 6.4 step 5). Only the user does these (R5), and none loses a fact."""

import uuid

from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import (
    FACT_MODELS,
    Commitment,
    Conflict,
    Event,
    ImportantDate,
    Mention,
    Person,
    PersonAlias,
    Place,
    Wish,
    event_people,
)
from app.schemas import PersonEditIn, SplitIn
from app.services import audit, conflicts, facts, identity, suggestions
from app.services.corrections import people_of

PERSON_COLUMNS = (
    (Commitment, "counterpart_person_id"),
    (Wish, "person_id"),
    (ImportantDate, "person_id"),
    (Place, "recommended_by_person_id"),
)


def get_active(db: Session, user_id: uuid.UUID, person_id: int) -> Person:
    person = db.scalar(
        select(Person)
        .where(Person.id == person_id, Person.user_id == user_id, Person.merged_into_id.is_(None))
        .with_for_update()
    )
    if not person:
        raise Refused(404, "Person not found")
    return person


def _snapshot(person: Person) -> dict:
    return {
        "display_name": person.display_name,
        "disambiguator": person.disambiguator,
        "relation": person.relation,
        "notes": person.notes,
        "aliases": sorted({alias.alias_normalised for alias in person.aliases}),
    }


def add_alias(person: Person, name: str, source: str = "user") -> None:
    if not (alias := identity.normalise_alias(name)):
        return
    for known in person.aliases:
        if known.alias_normalised == alias:
            if source == "user":
                known.source = "user"
            return
    person.aliases.append(PersonAlias(user_id=person.user_id, alias_normalised=alias, source=source))


def _check_distinguishable(db: Session, person: Person) -> None:
    alias = identity.normalise_alias(person.display_name)
    others = db.scalars(
        select(Person).where(Person.user_id == person.user_id, Person.id != person.id, Person.merged_into_id.is_(None))
    )
    label = (person.disambiguator or "").casefold()
    for other in others:
        if identity.normalise_alias(other.display_name) == alias and (other.disambiguator or "").casefold() == label:
            raise Refused(422, f'Another "{person.display_name}" exists. Add a short label to tell them apart')


def edit(db: Session, user_id: uuid.UUID, person_id: int, body: PersonEditIn) -> Person:
    person = get_active(db, user_id, person_id)
    before, given = _snapshot(person), body.model_dump(exclude_unset=True)
    for name in ("display_name", "disambiguator", "relation", "notes"):
        if name in given:
            if name == "display_name" and not given[name]:
                raise Refused(422, "A person needs a name")
            setattr(person, name, given[name])
    if {"display_name", "disambiguator"} & given.keys():
        _check_distinguishable(db, person)
        add_alias(person, person.display_name)
    for name in given.get("add_aliases") or []:
        add_alias(person, name)
    db.flush()
    audit.record(db, user_id, "user", "person.edited", "person", person.id, before, _snapshot(person))
    for fact in facts_of_person(db, person.id, only_current=True):
        suggestions.sync(db, fact)  # titles contain the name
    return person


def facts_of_person(db: Session, person_id: int, only_current: bool = False) -> list:
    events = select(Event).join(event_people).where(event_people.c.person_id == person_id)
    found = list(db.scalars(events.where(facts.current(Event)) if only_current else events))
    for model, column in PERSON_COLUMNS:
        query = select(model).where(getattr(model, column) == person_id)
        found += db.scalars(query.where(facts.current(model)) if only_current else query).all()
    return found


def merge(db: Session, user_id: uuid.UUID, person_id: int, other_id: int) -> Person:
    """Everything of `other` moves to `person`."""
    if person_id == other_id:
        raise Refused(422, "Pick two different people")
    first, second = sorted((person_id, other_id))
    locked = {p.id: p for p in (get_active(db, user_id, first), get_active(db, user_id, second))}
    person, other = locked[person_id], locked[other_id]
    before = {"kept": _snapshot(person), "merged": _snapshot(other)}

    moved = list(db.scalars(select(Mention.id).where(Mention.person_id == other_id)))
    db.execute(update(Mention).where(Mention.person_id == other_id).values(person_id=person_id))
    with_both = select(event_people.c.event_id).where(event_people.c.person_id == person_id)
    db.execute(delete(event_people).where(event_people.c.person_id == other_id, event_people.c.event_id.in_(with_both)))
    db.execute(update(event_people).where(event_people.c.person_id == other_id).values(person_id=person_id))
    for model, column in PERSON_COLUMNS:
        db.execute(update(model).where(getattr(model, column) == other_id).values({column: person_id}))
    for alias in other.aliases:
        add_alias(person, alias.alias_normalised, alias.source)
    person.relation = person.relation or other.relation
    if other.notes:
        person.notes = f"{person.notes}\n{other.notes}" if person.notes else other.notes
    db.execute(update(Person).where(Person.merged_into_id == other_id).values(merged_into_id=person_id))
    other.merged_into_id = person_id
    db.flush()
    db.expire_all()

    after = {**_snapshot(person), "merged_person_id": other_id, "mention_ids": moved}
    audit.record(db, user_id, "user", "person.merged", "person", person_id, before, after)
    now_theirs = facts_of_person(db, person_id, only_current=True)
    for fact in now_theirs:
        suggestions.sync(db, fact)
    conflicts.detect(db, user_id, now_theirs)  # two birthdays may now be one person's (R6)
    return person


def split(db: Session, user_id: uuid.UUID, person_id: int, body: SplitIn) -> Person:
    """Move some mentions, and the facts that came with them, to a new person."""
    source = get_active(db, user_id, person_id)
    mentions = db.scalars(select(Mention).where(Mention.person_id == person_id, Mention.user_id == user_id)).all()
    chosen = [mention for mention in mentions if mention.id in set(body.mention_ids)]
    if len(chosen) != len(set(body.mention_ids)):
        raise Refused(422, "Those mentions are not all this person's")
    staying = [mention for mention in mentions if mention not in chosen]
    if not staying:
        raise Refused(422, "That would move every mention. Rename the person instead")

    before = _snapshot(source)
    new = Person(user_id=user_id, display_name=body.display_name, disambiguator=body.disambiguator)
    db.add(new)
    db.flush()
    _check_distinguishable(db, new)
    new.relation = next((hint for m in chosen if (hint := (m.candidates or {}).get("relation_hint"))), None)
    add_alias(new, body.display_name)
    for mention in chosen:
        if not identity.is_initials(mention.surface_text):
            add_alias(new, mention.surface_text, "extraction")

    moving, staying_too = _moved_by(db, chosen, staying, facts_of_person(db, person_id))
    for fact in moving:
        if isinstance(fact, Event):
            if facts.key(fact) not in staying_too:
                db.execute(
                    delete(event_people).where(
                        event_people.c.event_id == fact.id, event_people.c.person_id == person_id
                    )
                )
            db.execute(insert(event_people).values(event_id=fact.id, person_id=new.id))
        else:
            column = next(column for model, column in PERSON_COLUMNS if isinstance(fact, model))
            if facts.key(fact) not in staying_too:
                setattr(fact, column, new.id)
    for mention in chosen:
        mention.person_id, mention.resolution = new.id, "user_confirmed"

    # A merge copies the other person's relation; splitting their mentions off takes it back, unless a mention
    # that stays also says it ("my cousin Ali" twice).
    staying_hints = {(m.candidates or {}).get("relation_hint") for m in staying}
    if source.relation and source.relation == new.relation and source.relation not in staying_hints:
        source.relation = None

    keep = {identity.normalise_alias(source.display_name)} | {identity.normalise_alias(m.surface_text) for m in staying}
    left = {identity.normalise_alias(m.surface_text) for m in chosen} - keep
    source.aliases[:] = [a for a in source.aliases if a.alias_normalised not in left or a.source == "user"]
    db.flush()
    db.expire_all()

    after = {**_snapshot(new), "from_person_id": person_id, "mention_ids": [m.id for m in chosen]}
    audit.record(db, user_id, "user", "person.split", "person", new.id, after=after)
    audit.record(db, user_id, "user", "person.split", "person", person_id, before, _snapshot(source))
    _close_settled_conflicts(db, user_id)
    touched = [fact for fact in moving if fact.status == "confirmed"]
    for fact in touched:
        suggestions.sync(db, fact)
    conflicts.detect(db, user_id, touched)
    return new


def _moved_by(db: Session, chosen: list, staying: list, linked: list) -> tuple[list, set]:
    """(facts that go to the new person, the ones of those that also stay with the old one)."""

    def named_by(mentions: list) -> set:
        keys = set()
        for mention in mentions:
            for link in (mention.candidates or {}).get("facts", []):
                if start := db.get(FACT_MODELS[link["type"]], link["id"]):
                    keys |= {facts.key(version) for version in facts.lineage(db, start)}
        return keys

    still_here = {mention.entry_id for mention in staying}
    whole_entries = {mention.entry_id for mention in chosen} - still_here
    moved_keys, staying_keys = named_by(chosen), named_by(staying)
    moving = [fact for fact in linked if fact.entry_id in whole_entries or facts.key(fact) in moved_keys]
    return moving, {facts.key(fact) for fact in moving if facts.key(fact) in staying_keys}


def _close_settled_conflicts(db: Session, user_id: uuid.UUID) -> None:
    """Two birthdays stop conflicting when they turn out to be two people's."""
    for row in db.scalars(select(Conflict).where(Conflict.user_id == user_id, Conflict.status == "open")).all():
        a, b = conflicts.sides(db, row)
        if a and b and {p.id for p in people_of(a)} != {p.id for p in people_of(b)}:
            conflicts.close(row, "both_valid")
    db.flush()
