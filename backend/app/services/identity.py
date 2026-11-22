"""Identity resolution (SPEC 6.4). Proposes only: it never creates, merges or guesses a person (R5)."""

import re
import unicodedata
import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Commitment,
    Event,
    ImportantDate,
    Mention,
    Person,
    PersonAlias,
    Place,
    Wish,
    event_people,
)
from app.schemas import Candidate

HONORIFICS = frozenset(
    "bhai bhaiya baji api apa sahab sb sir madam uncle aunty khala mamu chacha".split()
)
NOT_PEOPLE = frozenset(
    "i me my myself we us you he him his she her they them someone somebody everyone everybody "
    "main mein mujhe mujh mera meri hum humein woh wo".split()
)
FUZZY_THRESHOLD = 90
# Context only ranks candidates. It never turns an ambiguous name into a link (R5).
RELATION_BONUS, HONORIFIC_BONUS, CO_MENTION_BONUS, PLACE_BONUS = 0.5, 0.25, 0.2, 0.1

_RELATION_FILLER = frozenset("a an the my mine his her their our of from at in with mera meri mere ka ki ke se".split())
# Too vague to tell two people apart, so they neither confirm nor contradict.
_VAGUE_RELATION = frozenset("friend friends dost yaar buddy guy girl boy person one close best old new".split())
_SAME_RELATION = {
    word: group
    for group, words in {
        "classmate": "class classfellow batchmate batch coursemate uni university college campus nust fast",
        "teacher": "professor prof instructor lecturer ustad tutor",
        "colleague": "coworker office work job company teammate",
        "cousin": "cousins",
        "roommate": "flatmate hostel",
        "neighbour": "neighbor padosi",
    }.items()
    for word in words.split()
}


def _tokens(name: str) -> list[str]:
    text = unicodedata.normalize("NFKC", name).replace("’", "'")
    text = re.sub(r"'s\b", "", text, flags=re.IGNORECASE).replace("'", "")
    # Not \w: it drops the combining vowel signs of Urdu and Hindi names.
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split()


def _spelling(token: str) -> str:
    # Trailing "h" variants: Hamzah -> hamza, Sarah -> sara. Short words (Shah, Noah) are left alone.
    return token[:-1] if len(token) >= 5 and token.endswith("ah") else token


def normalise_alias(name: str) -> str:
    """A name that is only honorifics ("Mamu") is kept as it is."""
    tokens = [t.lower() for t in _tokens(name)]
    return " ".join(_spelling(t) for t in ([t for t in tokens if t not in HONORIFICS] or tokens))


def display_name(name: str) -> str:
    tokens = _tokens(name)
    return " ".join([t for t in tokens if t.lower() not in HONORIFICS] or tokens)


def spoken_name(name: str) -> str:
    """How a new person is labelled: as spoken, honorific included, so "Hamza bhai" stays recognisable."""
    tokens = _tokens(name)
    if tokens:
        tokens[0] = tokens[0][:1].upper() + tokens[0][1:]
    return " ".join(tokens)


def honorifics(name: str | None) -> set[str]:
    return {t.lower() for t in _tokens(name or "")} & HONORIFICS


def is_name(surface: str | None) -> bool:
    alias = normalise_alias(surface or "")
    return bool(alias) and alias not in NOT_PEOPLE


def is_initials(surface: str) -> bool:
    tokens = _tokens(display_name(surface))
    return bool(tokens) and (
        all(len(t) == 1 for t in tokens) or (len(tokens) == 1 and len(tokens[0]) == 2 and tokens[0].isupper())
    )


def relation_words(text: str | None) -> set[str]:
    """The words of a relation that can tell two people apart ("my uni friend" -> {"classmate"})."""
    words = set(re.findall(r"[^\W_]+", (text or "").lower())) - _RELATION_FILLER - _VAGUE_RELATION
    return {_SAME_RELATION.get(word, word) for word in words}


@dataclass(frozen=True)
class Context:
    """The rest of the entry a name appears in (SPEC 6.4 step 3)."""

    names: frozenset[str] = frozenset()  # normalised
    places: frozenset[str] = frozenset()  # casefolded


def find_candidates(
    db: Session, user_id: uuid.UUID, surface: str, relation: str | None = None, context: Context | None = None
) -> list[Candidate]:
    alias = normalise_alias(surface)
    if not alias:
        return []
    initials = is_initials(surface)
    rows = db.execute(
        select(Person, PersonAlias.alias_normalised, PersonAlias.source)
        .join(PersonAlias, PersonAlias.person_id == Person.id)
        .where(Person.user_id == user_id, Person.merged_into_id.is_(None))
    ).all()

    stated, titles = relation_words(relation), honorifics(surface)
    best: dict[int, Candidate] = {}
    for person, known, source in rows:
        if known == alias and (not initials or source == "user"):
            match, score = "exact", 1.0
        elif not initials and known != alias and (ratio := fuzz.ratio(known, alias)) >= FUZZY_THRESHOLD:
            match, score = "fuzzy", ratio / 100
        else:
            continue  # initials only ever match an alias the user registered
        if stated & relation_words(f"{person.relation or ''} {person.disambiguator or ''}"):
            score += RELATION_BONUS
        if titles & honorifics(person.display_name):
            score += HONORIFIC_BONUS
        if person.id not in best or (match == "exact" and best[person.id].match == "fuzzy"):
            best[person.id] = Candidate(
                person_id=person.id,
                display_name=person.display_name,
                disambiguator=person.disambiguator,
                relation=person.relation,
                match=match,
                score=round(score, 3),
            )
    if len(best) > 1 and context:
        _add_context_scores(db, user_id, best, alias, context)
    return sorted(best.values(), key=lambda c: (c.match != "exact", -c.score, c.person_id))


def _add_context_scores(
    db: Session, user_id: uuid.UUID, found: dict[int, Candidate], alias: str, context: Context
) -> None:
    others = context.names - {alias}
    for person_id, candidate in found.items():
        seen_in = select(Mention.entry_id).where(Mention.user_id == user_id, Mention.person_id == person_id)
        score = candidate.score
        if others:
            surfaces = db.scalars(select(Mention.surface_text).where(Mention.entry_id.in_(seen_in)))
            shared = others & {normalise_alias(surface) for surface in surfaces}
            score += CO_MENTION_BONUS * len(shared) / len(others)
        if context.places:
            names = db.scalars(select(Place.name).where(Place.entry_id.in_(seen_in), Place.status == "confirmed"))
            score += PLACE_BONUS if context.places & {name.casefold() for name in names} else 0
        candidate.score = round(score, 3)


@dataclass
class Decision:
    resolution: str
    person_id: int | None
    candidates: list[Candidate]


def decide(
    db: Session, user_id: uuid.UUID, surface: str, relation: str | None = None, context: Context | None = None
) -> Decision:
    candidates = find_candidates(db, user_id, surface, relation, context)
    if not candidates:
        return Decision("new_person", None, [])  # only a proposal: people are created at review
    exact = [c for c in candidates if c.match == "exact"]
    if len(exact) == 1:
        known = relation_words(f"{exact[0].relation or ''} {exact[0].disambiguator or ''}")
        stated = relation_words(relation)
        # A stated relation the one known Hamza is not known to have ("my cousin Hamza") may be a second Hamza.
        if not stated or stated & known:
            return Decision("auto", exact[0].person_id, candidates)
    return Decision("unresolved", None, candidates)


def resolve_question_name(db: Session, user_id: uuid.UUID, name: str, question: str = "") -> list[Candidate]:
    """One exact result means resolved; anything else non-empty means ask the user; none means unknown."""
    candidates = find_candidates(db, user_id, name)
    exact = [c for c in candidates if c.match == "exact"]
    if len(exact) == 1:
        return exact
    if not exact:
        # The reply to "Which Hamza?" arrives as "Hamza (uni)".
        people = db.scalars(select(Person).where(Person.user_id == user_id, Person.merged_into_id.is_(None)))
        wanted = normalise_alias(name)
        labelled = [
            p for p in people if p.disambiguator and normalise_alias(f"{p.display_name} {p.disambiguator}") == wanted
        ]
        if len(labelled) == 1:
            p = labelled[0]
            return [
                Candidate(
                    person_id=p.id,
                    display_name=p.display_name,
                    disambiguator=p.disambiguator,
                    relation=p.relation,
                    match="exact",
                    score=1.0,
                )
            ]
        return candidates

    words = f" {normalise_alias(question)} "
    named = [c for c in exact if c.disambiguator and f" {normalise_alias(c.disambiguator)} " in words]
    if len(named) == 1:
        return named
    # "Hamza bhai" in a question is the user's own label for one of the Hamzas.
    surface = re.escape(name.strip())
    spoken = re.search(rf"{surface}(?:\s+(?:{'|'.join(HONORIFICS)})\b)?", question, re.IGNORECASE)
    if titles := honorifics(name) | honorifics(spoken[0] if spoken else None):
        titled = [c for c in exact if titles & honorifics(c.display_name)]
        if len(titled) == 1:
            return titled
    return exact


def delete_person(db: Session, person: Person) -> None:
    """Also removes the records merged into them, which would otherwise come back to life, and their audit rows."""
    for absorbed in db.scalars(select(Person).where(Person.merged_into_id == person.id)).all():
        delete_person(db, absorbed)
    db.execute(
        delete(AuditLog).where(
            AuditLog.user_id == person.user_id, AuditLog.target_type == "person", AuditLog.target_id == person.id
        )
    )
    db.delete(person)
    db.flush()


def delete_unreferenced_people(db: Session, person_ids: set[int]) -> None:
    """After an entry is deleted (R9), drop people nothing refers to, unless the user wrote notes on them."""
    for person_id in person_ids:
        unreferenced = db.scalar(
            select(Person).where(
                Person.id == person_id,
                Person.notes.is_(None),
                ~or_(
                    select(Mention.id).where(Mention.person_id == person_id).exists(),
                    select(event_people.c.event_id)
                    .join(Event, Event.id == event_people.c.event_id)
                    .where(event_people.c.person_id == person_id)
                    .exists(),
                    select(Place.id).where(Place.recommended_by_person_id == person_id).exists(),
                    select(Commitment.id).where(Commitment.counterpart_person_id == person_id).exists(),
                    select(Wish.id).where(Wish.person_id == person_id).exists(),
                    select(ImportantDate.id).where(ImportantDate.person_id == person_id).exists(),
                ),
            )
        )
        if unreferenced:
            delete_person(db, unreferenced)
