import re
import unicodedata
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Birthday, Entry, Person, PersonAlias, Place, Promise, Wish, event_people

HONORIFICS = frozenset({"bhai", "bhaiya", "baji", "api", "sahab", "sir", "uncle", "aunty"})
NOT_PEOPLE = frozenset(
    "i me my myself we us you he him she her they them someone somebody everyone everybody".split()
)


def _tokens(name: str) -> list[str]:
    text = unicodedata.normalize("NFKC", name).replace("’", "'")
    text = re.sub(r"'s\b", "", text, flags=re.IGNORECASE).replace("'", "")
    # Not \w: it drops the combining vowel signs of Urdu and Hindi names.
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split()


def normalise_alias(name: str) -> str:
    """Lowercase and drop honorifics. A name that is only honorifics ("Uncle") is left as it is."""
    tokens = [t.lower() for t in _tokens(name)]
    return " ".join([t for t in tokens if t not in HONORIFICS] or tokens)


def display_name(name: str) -> str:
    tokens = _tokens(name)
    return " ".join([t for t in tokens if t.lower() not in HONORIFICS] or tokens)


def find_person(db: Session, user_id: uuid.UUID, name: str | None) -> Person | None:
    alias = normalise_alias(name or "")
    if not alias:
        return None
    return db.scalar(
        select(Person)
        .join(PersonAlias)
        .where(PersonAlias.user_id == user_id, PersonAlias.alias_normalised == alias)
    )


def resolve_person(db: Session, user_id: uuid.UUID, name: str | None) -> Person | None:
    """Exact alias lookup, otherwise a new person. Deliberately no fuzzy matching."""
    alias = normalise_alias(name or "")
    if not alias or alias in NOT_PEOPLE:
        return None
    if person := find_person(db, user_id, name):
        return person
    person = Person(user_id=user_id, canonical_name=display_name(name))
    person.aliases.append(PersonAlias(user_id=user_id, alias_normalised=alias))
    db.add(person)
    db.flush()
    return person


def lock_user(db: Session, user_id: uuid.UUID) -> None:
    """Two notes saved at once must not both create "Ali". Released at commit or rollback."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(user_id)))))


def delete_orphans(db: Session, user_id: uuid.UUID, deleted_transcript: str) -> None:
    """After an entry is deleted, drop people whom no remaining fact or transcript mentions.

    `people` has no entry_id, so the database cascade cannot do this.
    """

    def mentions(text: str, person: Person) -> bool:
        haystack = f" {normalise_alias(text)} "
        return any(f" {alias.alias_normalised} " in haystack for alias in person.aliases)

    everyone = db.scalars(select(Person).where(Person.user_id == user_id)).all()
    candidates = [p for p in everyone if mentions(deleted_transcript, p)]
    if not candidates:
        return
    remaining = db.scalars(
        select(Entry.transcript).where(Entry.user_id == user_id, Entry.transcript.is_not(None))
    ).all()
    for person in candidates:
        referenced = db.scalar(
            select(Person.id).where(
                Person.id == person.id,
                or_(
                    select(event_people.c.event_id).where(event_people.c.person_id == person.id).exists(),
                    select(Place.id).where(Place.recommended_by_person_id == person.id).exists(),
                    select(Promise.id).where(Promise.to_person_id == person.id).exists(),
                    select(Wish.id).where(Wish.person_id == person.id).exists(),
                    select(Birthday.id).where(Birthday.person_id == person.id).exists(),
                ),
            )
        )
        if not referenced and not any(mentions(text, person) for text in remaining):
            db.delete(person)
