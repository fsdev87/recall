"""Identity resolution (SPEC 6.4). Proposes only: it never creates, merges or guesses a person (R5)."""

import re
import unicodedata
import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Commitment, ImportantDate, Mention, Person, PersonAlias, Place, Wish, event_people
from app.schemas import Candidate

HONORIFICS = frozenset(
    "bhai bhaiya baji api apa sahab sb sir madam uncle aunty khala mamu chacha".split()
)
NOT_PEOPLE = frozenset(
    "i me my myself we us you he him his she her they them someone somebody everyone everybody".split()
)
FUZZY_THRESHOLD = 90
_RELATION_FILLER = frozenset("a an the my his her their our of from at in friend".split())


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


def is_name(surface: str | None) -> bool:
    alias = normalise_alias(surface or "")
    return bool(alias) and alias not in NOT_PEOPLE


def _is_initials(surface: str) -> bool:
    tokens = _tokens(display_name(surface))
    return bool(tokens) and (
        all(len(t) == 1 for t in tokens) or (len(tokens) == 1 and len(tokens[0]) == 2 and tokens[0].isupper())
    )


def _relation_words(text: str | None) -> set[str]:
    words = set(re.findall(r"[^\W_]+", (text or "").lower()))
    # "friend" is filler next to something more specific ("uni friend"), but not on its own.
    return words - _RELATION_FILLER or words


def find_candidates(db: Session, user_id: uuid.UUID, surface: str, relation: str | None = None) -> list[Candidate]:
    alias = normalise_alias(surface)
    if not alias:
        return []
    initials = _is_initials(surface)
    rows = db.execute(
        select(Person, PersonAlias.alias_normalised, PersonAlias.source)
        .join(PersonAlias, PersonAlias.person_id == Person.id)
        .where(Person.user_id == user_id, Person.merged_into_id.is_(None))
    ).all()

    best: dict[int, Candidate] = {}
    for person, known, source in rows:
        if known == alias and (not initials or source == "user"):
            match, score = "exact", 1.0
        elif not initials and known != alias and (ratio := fuzz.ratio(known, alias)) >= FUZZY_THRESHOLD:
            match, score = "fuzzy", ratio / 100
        else:
            continue  # initials only ever match an alias the user registered
        if relation and _relation_words(relation) & _relation_words(person.relation):
            score += 0.5
        if person.id not in best or (match == "exact" and best[person.id].match == "fuzzy"):
            best[person.id] = Candidate(
                person_id=person.id,
                display_name=person.display_name,
                disambiguator=person.disambiguator,
                relation=person.relation,
                match=match,
                score=round(score, 3),
            )
    return sorted(best.values(), key=lambda c: (c.match != "exact", -c.score, c.person_id))


@dataclass
class Decision:
    resolution: str
    person_id: int | None
    candidates: list[Candidate]


def decide(db: Session, user_id: uuid.UUID, surface: str, relation: str | None = None) -> Decision:
    candidates = find_candidates(db, user_id, surface, relation)
    if not candidates:
        return Decision("new_person", None, [])  # only a proposal: people are created at review
    exact = [c for c in candidates if c.match == "exact"]
    if len(exact) == 1:
        known, stated = _relation_words(exact[0].relation), _relation_words(relation)
        if not (known and stated and not known & stated):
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
    return named if len(named) == 1 else exact


def delete_unreferenced_people(db: Session, person_ids: set[int]) -> None:
    """After an entry is deleted (R9), drop people nothing refers to, unless the user wrote notes on them."""
    for person_id in person_ids:
        unreferenced = db.scalar(
            select(Person).where(
                Person.id == person_id,
                Person.notes.is_(None),
                ~or_(
                    select(Mention.id).where(Mention.person_id == person_id).exists(),
                    select(event_people.c.event_id).where(event_people.c.person_id == person_id).exists(),
                    select(Place.id).where(Place.recommended_by_person_id == person_id).exists(),
                    select(Commitment.id).where(Commitment.counterpart_person_id == person_id).exists(),
                    select(Wish.id).where(Wish.person_id == person_id).exists(),
                    select(ImportantDate.id).where(ImportantDate.person_id == person_id).exists(),
                ),
            )
        )
        if unreferenced:
            db.delete(unreferenced)
