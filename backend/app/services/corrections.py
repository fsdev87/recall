"""Corrections and status updates (SPEC 6.7).

The LLM picks a target from facts that code read, and names a field. Code checks the choice, resolves
dates and people, and stores a proposal. Only the user's confirmation applies it, as a new version.
"""

import datetime as dt
import re
import uuid
from typing import Literal

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import (
    FACT_MODELS,
    AuditLog,
    Commitment,
    Entry,
    Event,
    Mention,
    PendingCorrection,
    UserAnchor,
)
from app.services import audit, dates, facts, identity, llm
from app.services.calls import record_call

PROMPT_VERSION = "correct_v2"
MAX_FACTS = 80
MATCH_SCORE, CLEAR_LEAD, NAMED_BONUS = 62, 8, 20

Field = Literal["date", "time", "modality", "description", "place", "person", "state", "direction", "item", "name"]


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact: str | None
    others: list[str]
    field: Field | None
    new: str | None
    old: str | None


# ---------- Reading ----------


def people_of(fact) -> list:
    if isinstance(fact, Event):
        return list(fact.people)
    person = getattr(fact, "person", None) or getattr(fact, "counterpart", None) or getattr(fact, "recommended_by", None)
    return [person] if person else []


def words_of(fact) -> str:
    for name in ("description", "item", "name", "title"):
        if value := getattr(fact, name, None):
            return value
    return getattr(fact, "kind", "") or ""


def find_facts(db: Session, user_id: uuid.UUID, people: set[int], text: str) -> list:
    """Read-only: the facts a correction could be about, most recent entry first."""
    found = [
        fact
        for model in FACT_MODELS.values()
        for fact in db.scalars(select(model).where(model.user_id == user_id, facts.current(model)))
    ]
    if people:
        found = [fact for fact in found if people & {person.id for person in people_of(fact)}] or found
    if len(found) > MAX_FACTS:
        wording = text.casefold()
        found.sort(key=lambda f: (-fuzz.token_set_ratio(words_of(f).casefold(), wording), -f.entry_id))
        found = found[:MAX_FACTS]
    return sorted(found, key=lambda f: (-f.entry_id, f.id))


def _day(value: dt.date) -> str:
    return f"{value:%A} {value.day} {value:%B %Y}"


def _line(fact) -> str:
    fact_type, fact_id = facts.key(fact)
    parts = [f"{fact_type}:{fact_id}", words_of(fact)]
    if names := [person.display_name for person in people_of(fact)]:
        parts.append("people: " + ", ".join(names))
    if day := getattr(fact, "event_date", None) or getattr(fact, "due_date", None):
        parts.append(f"date: {_day(day)}")
    elif phrase := getattr(fact, "date_phrase", None):
        parts.append(f'date: unclear, said "{phrase}"')
    if at := getattr(fact, "event_time", None):
        parts.append(f"time: {at:%H:%M}")
    if getattr(fact, "month", None) and getattr(fact, "day", None):
        parts.append(f"date: {dt.date(2000, fact.month, fact.day):%B} {fact.day}")
    for name in ("event_type", "modality", "state", "direction"):
        if value := getattr(fact, name, None):
            parts.append(f"{name}: {value}")
    if isinstance(fact, Event) and fact.place:
        parts.append(f"place: {fact.place.name}")
    return " | ".join(parts)


# ---------- Proposing from a message ----------


class Proposal(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    answer: str
    answer_type: Literal["correction_proposed", "clarify", "unknown", "full"]
    correction: PendingCorrection | None = None
    entry_ids: list[int] = []
    options: list[dict] = []
    tools_used: list[str] = []


def _choose(text: str, shown: list[str]) -> Target:
    prompt = "Saved facts:\n" + "\n".join(shown) + f"\n\nMessage: {text}"
    return llm.structured("correct", PROMPT_VERSION, prompt, Target)


def propose(db: Session, user_id: uuid.UUID, text: str, names: list[str], now: dt.datetime) -> Proposal:
    used: list[str] = []
    people: set[int] = set()
    for name in names:
        if not identity.is_name(name):
            continue
        used.append("resolve_person")
        with record_call("tool:resolve_person", prompt_version=PROMPT_VERSION):
            found = identity.resolve_question_name(db, user_id, name, text)
        if len(found) == 1 and found[0].match == "exact":
            people.add(found[0].person_id)
        elif found:  # R5
            labels = [f"{c.display_name} ({c.disambiguator})" if c.disambiguator else c.display_name for c in found]
            options = [c.model_dump(include={"display_name", "disambiguator"}) | {"id": c.person_id} for c in found]
            question = (
                f"Did you mean {labels[0]}?"
                if len(labels) == 1
                else f"Which {identity.display_name(name)}: {', '.join(labels[:-1])} or {labels[-1]}?"
            )
            return Proposal(answer=question, answer_type="clarify", options=options, tools_used=used)

    used.append("find_facts")
    with record_call("tool:find_facts", prompt_version=PROMPT_VERSION):
        candidates = find_facts(db, user_id, people, text)
    if not candidates:
        return Proposal(answer="I couldn't find anything saved to change.", answer_type="unknown", tools_used=used)

    by_key = {f"{kind}:{fact_id}": fact for fact in candidates for kind, fact_id in [facts.key(fact)]}
    shown = [_line(fact) for fact in candidates]
    anchors = db.scalars(select(UserAnchor).where(UserAnchor.user_id == user_id)).all()
    db.expunge_all()  # keep the facts readable, and hold no connection during the model call
    db.rollback()
    target = _choose(text, shown)

    def say(answer: str, kind: str = "clarify", entries=()) -> Proposal:
        return Proposal(answer=answer, answer_type=kind, entry_ids=list(entries), tools_used=used)

    chosen = by_key.get(target.fact or "")
    others = [by_key[key] for key in dict.fromkeys(target.others) if key in by_key and key != target.fact]
    if others:
        options = [fact for fact in [chosen, *others] if fact is not None][:4]
        listed = "; ".join(f"{_describe(fact)} [entry:{fact.entry_id}]" for fact in options)
        return say(f"Which one do you mean? {listed}", entries=[fact.entry_id for fact in options])
    if chosen is None or not target.field:
        return say("I couldn't find which saved fact you mean.", "unknown")

    model, fact_id = type(chosen), chosen.id
    chosen = db.scalar(select(model).where(model.id == fact_id, model.user_id == user_id, facts.current(model)))
    if chosen is None:
        return say("That fact changed while I was looking. Please try again.", "unknown")
    if problem := _old_value_mismatch(chosen, target):
        return say(problem, entries=[chosen.entry_id])

    try:
        fact, field, value = patch(db, chosen, target, text, now, anchors)
    except Refused as refusal:
        return say(refusal.message, entries=[chosen.entry_id])
    old = current_value(fact, field)
    if jsonable_encoder(old) == jsonable_encoder(value):
        return say(f"That is already what is saved for {_describe(fact)} [entry:{fact.entry_id}].", "full", [fact.entry_id])

    row = store(db, fact, field, value, text)
    answer = (
        f"Change {_field_name(field)} of {_describe(fact)} from {_show(db, field, old)} to "
        f"{_show(db, field, value)}? [entry:{fact.entry_id}] Nothing changes until you confirm."
    )
    return Proposal(
        answer=answer,
        answer_type="correction_proposed",
        correction=row,
        entry_ids=[fact.entry_id],
        tools_used=used,
    )


def _old_value_mismatch(fact, target: Target) -> str | None:
    """ "Not Tuesday" must not land on a Monday fact, whatever the model chose."""
    if target.field != "date" or not target.old:
        return None
    said = {dates.WEEKDAYS[w] for w in re.findall(r"[a-z]+", target.old.casefold()) if w in dates.WEEKDAYS}
    day = getattr(fact, "event_date", None) or getattr(fact, "due_date", None)
    if said and day and day.weekday() not in said:
        return f"The closest I found is {_describe(fact)} on {_day(day)} [entry:{fact.entry_id}]. Which one do you mean?"
    return None


def patch(db: Session, fact, target: Target, text: str, now: dt.datetime, anchors) -> tuple:
    """(fact, column, value). Dates, times and people are worked out here, never by the model (R1)."""
    field, new = target.field, (target.new or "").strip()
    fact_type = facts.TYPE_OF[type(fact)]
    if not new:
        raise Refused(422, "What should it be instead?")
    if field in ("date", "time", "person", "place", "name") and new.casefold() not in text.casefold():
        raise Refused(422, "I couldn't tell the new value from your message. Please say it again.")

    if field == "date" and fact_type == "important_date":
        base = dt.date(now.year, fact.month or 1, 1)
        found = dates.resolve_month_day(new, now)
        if not found and fact.month and (day := re.fullmatch(r"(?:the )?(\d{1,2})(?:st|nd|rd|th)?", new.casefold())):
            found = base.month, int(day[1]), fact.year  # "the 5th, not the 6th" keeps the month
        if not found:
            raise Refused(422, f'I can\'t turn "{new}" into a day and month. Please give the date.')
        facts.check_date(found[0], found[1])
        return fact, "month_day", {"month": found[0], "day": found[1], "year": found[2] or fact.year}
    if field == "date":
        column = "due_date" if fact_type == "commitment" else "event_date"
        if not hasattr(fact, column):
            raise Refused(422, "That fact has no date.")
        past = fact_type == "event" and fact.modality == "happened"
        day = dates.resolve_correction(new, getattr(fact, column), now, "past" if past else "future", anchors)
        if not day:
            raise Refused(422, f'I can\'t turn "{new}" into a day. Please give the date.')
        return fact, column, day
    if field == "time" and hasattr(fact, "event_time"):
        if at := dates.resolve_time(new) or dates.resolve_time(text):
            return fact, "event_time", at
        raise Refused(422, f'Is "{new}" morning or evening? Please give the time with am or pm.')

    if field == "place":
        if fact_type == "place":
            return fact, "name", new
        if fact_type == "screenshot_item":
            return fact, "venue", new
        if fact_type == "event" and fact.place and fact.place.status == "confirmed":
            return fact.place, "name", new
        raise Refused(422, "That event has no saved place to change. Add it by editing the event.")
    if field == "name" and fact_type == "place":
        return fact, "name", new
    if field == "description":
        column = {"event": "description", "commitment": "description", "screenshot_item": "title"}.get(fact_type)
        if column:
            return fact, column, new
    if field == "item" and fact_type == "wish":
        return fact, "item", new

    choices = {
        ("commitment", "state"): ("open", "done", "cancelled"),
        ("commitment", "direction"): ("i_owe", "owed_to_me"),
        ("event", "modality"): ("happened", "planned", "tentative", "cancelled"),
    }
    if (allowed := choices.get((fact_type, field))) and new in allowed:
        return fact, field, new

    if field == "person":
        found = identity.resolve_question_name(db, fact.user_id, new, text)
        if len(found) != 1 or found[0].match != "exact":
            raise Refused(422, f'I can\'t tell who "{new}" is. Pick the person by editing the fact.')
        person_id = found[0].person_id
        if fact_type == "event":
            keep = {person.id for person in fact.people}
            if target.old:
                gone = identity.normalise_alias(target.old)
                keep -= {p.id for p in fact.people if gone in {a.alias_normalised for a in p.aliases}}
            elif len(keep) == 1:
                keep = set()
            return fact, "person_ids", sorted(keep | {person_id})
        column = {
            "commitment": "counterpart_person_id",
            "wish": "person_id",
            "important_date": "person_id",
            "place": "recommended_by_person_id",
        }.get(fact_type)
        if column:
            return fact, column, person_id
    raise Refused(422, "I can't change that from a message. Edit the fact instead.")


def current_value(fact, field: str):
    if field == "month_day":
        return {"month": fact.month, "day": fact.day, "year": fact.year}
    return facts.value_of(fact, field)


def store(db: Session, fact, field: str, value, text: str) -> PendingCorrection:
    """No duplicate proposals."""
    fact_type, fact_id = facts.key(fact)
    value = jsonable_encoder(value)
    waiting = db.scalars(
        select(PendingCorrection).where(
            PendingCorrection.user_id == fact.user_id,
            PendingCorrection.fact_type == fact_type,
            PendingCorrection.fact_id == fact_id,
            PendingCorrection.field == field,
            PendingCorrection.status == "proposed",
        )
    ).all()
    for row in waiting:
        if row.new_value == value:
            return row
    row = PendingCorrection(
        user_id=fact.user_id,
        input_text=text,
        fact_type=fact_type,
        fact_id=fact_id,
        field=field,
        old_value=jsonable_encoder(current_value(fact, field)),
        new_value=value,
        status="proposed",
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


def _field_name(field: str) -> str:
    return {
        "event_date": "the date", "due_date": "the due date", "month_day": "the date", "event_time": "the time",
        "modality": "the status", "state": "the status", "person_ids": "who was there",
        "person_id": "the person", "counterpart_person_id": "the person",
        "recommended_by_person_id": "who recommended it",
    }.get(field, f"the {field.replace('_', ' ')}")


def _describe(fact) -> str:
    return f'"{words_of(fact)}"' + "".join(f" ({person.display_name})" for person in people_of(fact)[:1])


def _show(db: Session, field: str, value) -> str:
    from app.models import Person

    if value in (None, [], ""):
        return "nothing"
    if field in ("event_date", "due_date"):
        return _day(value)
    if field == "month_day":
        return f"{value['day']} {dt.date(2000, value['month'], 1):%B}" if value["month"] and value["day"] else "nothing"
    if field == "event_time":
        return f"{value:%H:%M}"
    if field == "person_ids" or field.endswith("person_id"):
        ids = value if isinstance(value, list) else [value]
        return ", ".join(person.display_name for i in ids if (person := db.get(Person, i)))
    return f'"{value}"'


# ---------- Proposing from a committed entry ----------

_CANCELLED = re.compile(r"\b(?:cancel\w*|called off|is off|no longer|not needed|no need|nahi (?:ho|ja)\w*)\b", re.I)
_CHANGED = re.compile(r"\b(?:postpone\w*|moved|reschedul\w*|instead|changed|delayed|pushed)\b", re.I)


def propose_status_updates(db: Session, entry: Entry) -> list[PendingCorrection]:
    """SPEC 6.5: an entry's "I already sent those notes" becomes a proposal on the matching commitment."""
    extracted = audit.latest(db, entry.user_id, "entry", entry.id, "entry.extracted")
    updates = ((extracted.after or {}) if extracted else {}).get("status_updates") or []
    named = set(
        db.scalars(select(Mention.person_id).where(Mention.entry_id == entry.id, Mention.person_id.is_not(None)))
    )
    proposed = []
    for update in updates:
        said = f"{update['description']} {update['source_span']}"
        if _CHANGED.search(said):
            continue  # what it changed to is for the user to say
        cancelled = bool(_CANCELLED.search(said))
        targets = []
        if update.get("refers_to") != "event":
            targets += db.scalars(
                select(Commitment).where(
                    Commitment.user_id == entry.user_id,
                    Commitment.entry_id != entry.id,
                    Commitment.state == "open",
                    facts.current(Commitment),
                )
            ).all()
        if cancelled and update.get("refers_to") != "commitment":
            targets += db.scalars(
                select(Event).where(
                    Event.user_id == entry.user_id,
                    Event.entry_id != entry.id,
                    Event.modality.in_(("planned", "tentative")),
                    facts.current(Event),
                )
            ).all()
        if not (target := best_match(update, targets, named)):
            continue
        field, value = ("state", "cancelled" if cancelled else "done")
        if isinstance(target, Event):
            field = "modality"
        row = store(db, target, field, value, update["source_span"])
        # There is no column for the entry it came from. Deletion (R9) and completed_by_entry_id need it.
        audit.record(db, entry.user_id, "system", "correction.proposed", "correction", row.id, after={"entry_id": entry.id})
        proposed.append(row)
    return proposed


_STOP = frozenset("a an the to of my his her their those that this it i he she they him them already just ko ne".split())


# F9 (A4): past forms, synonyms and Roman Urdu verbs map to one word, so "returned the book", "gave back
# the book" and "kitaab wapas kar di" all meet "return the book".
_SAME = {
    "sent": "send", "bheji": "send", "bheja": "send", "bhej": "send", "emailed": "send", "mailed": "send",
    "gave": "give", "given": "give", "de": "give", "di": "give", "diya": "give", "handed": "give",
    "paid": "pay", "transferred": "pay", "returned": "return", "wapas": "return", "back": "return",
    "brought": "bring", "laya": "bring", "layi": "bring", "bought": "buy", "kharid": "buy", "kharida": "buy",
    "finished": "do", "completed": "do", "done": "do", "did": "do", "kar": "do", "kiya": "do", "submitted": "submit",
    "called": "call", "phoned": "call", "rang": "call", "met": "meet", "mila": "meet", "mili": "meet",
    "kitaab": "book", "kitab": "book", "paise": "money", "paisay": "money", "rupees": "money", "rs": "money",
}
_STEMS = ("ing", "ed", "es", "s")


def _stem(word: str) -> str:
    word = _SAME.get(word, word)
    for ending in _STEMS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return _SAME.get(word[: -len(ending)], word[: -len(ending)])
    return word


def _content(text: str, names: set[str]) -> str:
    words = re.findall(r"[^\W_]+", text.casefold())
    kept = [_stem(w) for w in words if w not in _STOP and w not in names and w not in identity.HONORIFICS]
    return " ".join(dict.fromkeys(w for w in kept if w))


def best_match(update: dict, targets: list, named: set[int]):
    """The one clear match, or None. An unclear match is no proposal."""
    scored = []
    for target in targets:
        people = people_of(target)
        ids = {person.id for person in people}
        if named and ids and not named & ids:
            continue  # about somebody else
        names = {word for person in people for word in identity.normalise_alias(person.display_name).split()}
        wanted = _content(target.description, names)
        score = max(
            fuzz.token_set_ratio(wanted, _content(update["description"], names)),
            fuzz.token_set_ratio(wanted, _content(update["source_span"], names)),
        )
        if score >= MATCH_SCORE:
            scored.append((score + (NAMED_BONUS if named & ids else 0), target))
    scored.sort(key=lambda row: -row[0])
    if not scored:
        # F9 (A4): "Gave Ali his thing back" with only one open promise to Ali is that promise. Only when the
        # update names the person and they have exactly one candidate, so nothing is guessed between two.
        theirs = [t for t in targets if named and {p.id for p in people_of(t)} & named]
        return theirs[0] if len(theirs) == 1 and len(named) == 1 else None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < CLEAR_LEAD:
        return None
    return scored[0][1]


def source_entry(db: Session, correction: PendingCorrection) -> int | None:
    row = audit.latest(db, correction.user_id, "correction", correction.id, "correction.proposed")
    return (row.after or {}).get("entry_id") if row else None


def proposed_by_entry(db: Session, user_id: uuid.UUID, entry_id: int) -> list[int]:
    rows = db.scalars(
        select(AuditLog).where(AuditLog.user_id == user_id, AuditLog.action == "correction.proposed")
    )
    return [row.target_id for row in rows if (row.after or {}).get("entry_id") == entry_id]


# ---------- Deciding ----------


def get_owned(db: Session, user_id: uuid.UUID, correction_id: int) -> PendingCorrection:
    row = db.scalar(
        select(PendingCorrection)
        .where(PendingCorrection.id == correction_id, PendingCorrection.user_id == user_id)
        .with_for_update()
    )
    if not row:
        raise Refused(404, "Correction not found")
    return row


def apply(db: Session, user_id: uuid.UUID, correction_id: int) -> PendingCorrection:
    from app.services import changes  # changes imports this module

    row = get_owned(db, user_id, correction_id)
    if row.status == "applied":
        return row  # applying twice makes one version
    if row.status != "proposed":
        raise Refused(409, "This correction was dismissed")
    fact = facts.latest(db, facts.get_owned(db, user_id, row.fact_type, row.fact_id, lock=True))
    if fact is None or jsonable_encoder(current_value(fact, row.field)) != row.old_value:
        raise Refused(409, "That fact has changed since this was proposed")

    raw = row.new_value if row.field == "month_day" else {row.field: row.new_value}
    edit = facts.parse_changes(row.fact_type, raw)
    if row.field == "state" and row.new_value == "done" and (entry_id := source_entry(db, row)):
        if db.scalar(select(Entry.id).where(Entry.id == entry_id, Entry.user_id == user_id)):
            edit["completed_by_entry_id"] = entry_id
    changes.apply_edit(db, fact, edit, "correction")

    row.status = "applied"
    versions = [version.id for version in facts.lineage(db, fact)]
    for rival in db.scalars(
        select(PendingCorrection).where(
            PendingCorrection.user_id == user_id,
            PendingCorrection.id != row.id,
            PendingCorrection.fact_type == row.fact_type,
            PendingCorrection.fact_id.in_(versions),
            PendingCorrection.field == row.field,
            PendingCorrection.status == "proposed",
        )
    ):
        rival.status = "dismissed"
    audit.record(db, user_id, "user", "correction.applied", "correction", row.id)
    db.flush()
    return row


def dismiss(db: Session, user_id: uuid.UUID, correction_id: int) -> PendingCorrection:
    row = get_owned(db, user_id, correction_id)
    if row.status == "applied":
        raise Refused(409, "This correction was already applied")
    row.status = "dismissed"
    audit.record(db, user_id, "user", "correction.dismissed", "correction", row.id)
    db.flush()
    return row
