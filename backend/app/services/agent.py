"""Question agent (SPEC 7).

The model picks read-only tools and words the answer. The tools do all the counting and date work on
current facts only (R1, R2). The model can only use dates and person ids that a tool gave it in the
same question, so it cannot compute a date or guess which Hamza is meant.
"""

import calendar
import datetime as dt
import logging
import re
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from types import SimpleNamespace

from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    FACT_MODELS,
    Commitment,
    Conflict,
    Entry,
    EntryRevision,
    Event,
    ImportantDate,
    Mention,
    Person,
    Place,
    UserAnchor,
    Wish,
    event_people,
)
from app.services import dates, identity, llm, search
from app.services.calls import record_call
from app.services.facts import current
from app.services.history import happened

log = logging.getLogger("recall.agent")

PROMPT_VERSION = "agent_v5"
NO_EVIDENCE = "I don't know based on your entries."
PARTIAL = "[partial]"
MAX_TOOL_CALLS = 5
MAX_ROWS = 50
_TYPE_OF = {model: name for name, model in FACT_MODELS.items()}

# ---------- Reading facts ----------


def _person(person: Person | None) -> dict | None:
    if person is None:
        return None
    return {"person_id": person.id, "name": person.display_name, "disambiguator": person.disambiguator}


def _when(day: dt.date | None, today: dt.date) -> dict:
    """So the model never works out a weekday or whether a day has passed."""
    if not day:
        return {}
    relation = "today" if day == today else "past" if day < today else "upcoming"
    return {"weekday": day.strftime("%A"), "when": relation}


def describe(db: Session, facts: list, today: dt.date) -> list[dict]:
    """Facts as the model sees them: resolved dates, and never a bare relative phrase."""
    entry_ids = {fact.entry_id for fact in facts}
    recorded: dict[int, dt.datetime] = {}
    if entry_ids:
        recorded = dict(db.execute(select(Entry.id, Entry.recorded_at).where(Entry.id.in_(entry_ids))).all())

    def undated_note(day: dt.date | None, phrase: str | None, entry_id: int) -> str | None:
        # Passing "last Tuesday" through gets it repeated weeks later, when it is false.
        if day or not phrase:
            return None
        return f'no exact date; on {dates.local_date(recorded[entry_id]).isoformat()} you said "{phrase}"'

    described = []
    for fact in facts:
        item = {"fact": f"{_TYPE_OF[type(fact)]}:{fact.id}", "entry_id": fact.entry_id}
        if isinstance(fact, Event):
            item |= {
                "description": fact.description,
                "event_type": fact.event_type,
                "modality": fact.modality,
                "date": fact.event_date.isoformat() if fact.event_date else None,
                **_when(fact.event_date, today),
                "time": fact.event_time.isoformat("minutes") if fact.event_time else None,
                "undated_note": undated_note(fact.event_date, fact.date_phrase, fact.entry_id),
                "place": fact.place.name if fact.place and fact.place.status == "confirmed" else None,
                "people": [_person(person) for person in fact.people],
            }
        elif isinstance(fact, Commitment):
            item |= {
                "description": fact.description,
                "direction": fact.direction,
                "state": fact.state,
                "counterpart": _person(fact.counterpart),
                "due_date": fact.due_date.isoformat() if fact.due_date else None,
                **_when(fact.due_date, today),
                "days_until_due": (fact.due_date - today).days if fact.due_date else None,
                "overdue": bool(fact.state == "open" and fact.due_date and fact.due_date < today),
                "undated_note": undated_note(fact.due_date, fact.date_phrase, fact.entry_id),
            }
        elif isinstance(fact, ImportantDate):
            item |= {"person": _person(fact.person), "kind": fact.kind}
            item |= {"month": fact.month, "day": fact.day, "year": fact.year}
            if fact.month and fact.day:
                following = dates.next_occurrence(fact.month, fact.day, today)
                item |= {
                    "date_text": f"{fact.day} {calendar.month_name[fact.month]}",
                    "next_date": following.isoformat(),
                    "weekday": following.strftime("%A"),
                    "days_until": (following - today).days,
                }
        elif isinstance(fact, Wish):
            item |= {"person": _person(fact.person), "item": fact.item, "note": fact.note}
        elif isinstance(fact, Place):
            item |= {"name": fact.name, "note": fact.note, "recommended_by": _person(fact.recommended_by)}
        else:
            item |= {"title": fact.title, "venue": fact.venue, "category": fact.category}
            item |= {"date": fact.event_date.isoformat() if fact.event_date else None}
            item |= _when(fact.event_date, today)
            item |= {"time": fact.event_time.isoformat("minutes") if fact.event_time else None}
        described.append(item)
    return described


def _within(day: dt.date | None, start: dt.date | None, end: dt.date | None) -> bool:
    if not (start or end):
        return True
    return bool(day) and (not start or day >= start) and (not end or day <= end)


# ---------- Tools (SPEC 7.3) ----------


def resolve_person(db: Session, user_id: uuid.UUID, name: str, question: str = "") -> dict:
    found = identity.resolve_question_name(db, user_id, name, question)
    if not found:
        return {"status": "not_found"}
    people = [
        {"person_id": c.person_id, "name": c.display_name, "disambiguator": c.disambiguator} for c in found
    ]
    if len(found) == 1 and found[0].match == "exact":
        return {"status": "resolved", **people[0]}
    return {"status": "ambiguous", "asked": identity.display_name(name), "options": people}


def last_seen(
    db: Session, user_id: uuid.UUID, person_id: int, before: dt.date | None = None, *, today: dt.date | None = None
) -> dict:
    today = today or dates.today()
    for event, day, estimated in happened(db, user_id, person_id, today):
        if day and (not before or day <= before):
            seen = describe(db, [event], today)[0]
            seen |= {"date": day.isoformat(), **_when(day, today)}
            seen |= {"date_is_recording_day": estimated, "days_ago": (today - day).days}
            return {"found": True, **seen}
    return {"found": False}


def list_meetings(
    db: Session,
    user_id: uuid.UUID,
    person_id: int | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    """Every event, past and planned, with one person or with anyone. Each is labelled with type and modality."""
    today = today or dates.today()
    query = select(Event).where(Event.user_id == user_id, Event.modality != "cancelled", current(Event))
    if person_id:
        query = query.join(event_people).where(event_people.c.person_id == person_id)
    events = db.scalars(query.order_by(Event.event_date.desc().nulls_last(), Event.id.desc())).all()

    recording_day: dict[int, dt.date] = {}
    unsaid = [e for e in events if e.modality == "happened" and not e.event_date and not e.date_phrase]
    if unsaid:
        recorded = dict(
            db.execute(select(Entry.id, Entry.recorded_at).where(Entry.id.in_({e.entry_id for e in unsaid}))).all()
        )
        recording_day = {e.id: dates.local_date(recorded[e.entry_id]) for e in unsaid}
    events = [e for e in events if _within(e.event_date or recording_day.get(e.id), start, end)]
    meetings = describe(db, events[:MAX_ROWS], today)
    for event, item in zip(events, meetings, strict=False):
        if event.id in recording_day:
            day = recording_day[event.id]
            item |= {"date": day.isoformat(), **_when(day, today), "date_is_recording_day": True}
    return {"found": bool(events), "meetings": meetings}


def count_meetings(
    db: Session,
    user_id: uuid.UUID,
    person_id: int,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    today = today or dates.today()
    rows = [
        row
        for row in happened(db, user_id, person_id, today)
        if row[0].event_type == "meeting" and _within(row[1], start, end)
    ]
    meetings = describe(db, [event for event, _, _ in rows[:MAX_ROWS]], today)
    for item, (_, day, estimated) in zip(meetings, rows, strict=False):
        item |= {"date": day.isoformat() if day else None, **_when(day, today), "date_is_recording_day": estimated}
    return {"found": bool(rows), "count": len(rows), "meetings": meetings}


def get_important_dates(db: Session, user_id: uuid.UUID, person_id: int, *, today: dt.date | None = None) -> dict:
    rows = db.scalars(
        select(ImportantDate).where(
            ImportantDate.user_id == user_id, ImportantDate.person_id == person_id, current(ImportantDate)
        )
    ).all()
    return {"found": bool(rows), "important_dates": describe(db, rows, today or dates.today())}


def next_occurrence(
    db: Session,
    user_id: uuid.UUID,
    person_id: int | None = None,
    kind: str | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    """Soonest first. The filters exist so the model never has to compare dates itself."""
    query = select(ImportantDate).where(
        ImportantDate.user_id == user_id, ImportantDate.month.is_not(None), current(ImportantDate)
    )
    if person_id:
        query = query.where(ImportantDate.person_id == person_id)
    if kind:
        query = query.where(ImportantDate.kind == kind)
    items = describe(db, db.scalars(query).all(), today or dates.today())
    items = [i for i in items if "next_date" in i and _within(dt.date.fromisoformat(i["next_date"]), start, end)]
    items.sort(key=lambda item: item["days_until"])
    return {"found": bool(items), "count": len(items), "occurrences": items[:MAX_ROWS]}


def list_commitments(
    db: Session,
    user_id: uuid.UUID,
    state: str | None = None,
    direction: str | None = None,
    person_id: int | None = None,
    due_before: dt.date | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    query = select(Commitment).where(Commitment.user_id == user_id, current(Commitment))
    if state:
        query = query.where(Commitment.state == state)
    if direction:
        query = query.where(Commitment.direction == direction)
    if person_id:
        query = query.where(Commitment.counterpart_person_id == person_id)
    if due_before:
        query = query.where(Commitment.due_date <= due_before)  # inclusive, like every range here
    rows = db.scalars(query.order_by(Commitment.due_date.asc().nulls_last(), Commitment.id)).all()
    return {
        "found": bool(rows),
        "count": len(rows),
        "commitments": describe(db, rows[:MAX_ROWS], today or dates.today()),
    }


def get_person_profile(db: Session, user_id: uuid.UUID, person_id: int, *, today: dt.date | None = None) -> dict:
    today = today or dates.today()
    person = db.scalar(select(Person).where(Person.id == person_id, Person.user_id == user_id))
    if not person:
        return {"found": False}

    def current_rows(model, column):
        query = select(model).where(model.user_id == user_id, column == person_id, current(model))
        return describe(db, db.scalars(query).all(), today)

    return {
        "found": True,
        **_person(person),
        "relation": person.relation,
        "last_seen": last_seen(db, user_id, person_id, today=today),
        "meetings_last_30_days": count_meetings(
            db, user_id, person_id, today - dt.timedelta(days=30), today, today=today
        ),
        "important_dates": current_rows(ImportantDate, ImportantDate.person_id),
        "wishes": current_rows(Wish, Wish.person_id),
        "open_commitments": list_commitments(db, user_id, state="open", person_id=person_id, today=today),
        "upcoming_events": list_meetings(db, user_id, person_id, start=today, today=today)["meetings"],
        "recommended_places": current_rows(Place, Place.recommended_by_person_id),
    }


def list_conflicts(
    db: Session, user_id: uuid.UUID, person_id: int | None = None, *, today: dt.date | None = None
) -> dict:
    today = today or dates.today()
    conflicts = []
    for row in db.scalars(select(Conflict).where(Conflict.user_id == user_id, Conflict.status == "open")):
        model = FACT_MODELS[row.fact_type]
        pair = [
            db.scalar(select(model).where(model.id == fact_id, current(model)))
            for fact_id in (row.fact_a_id, row.fact_b_id)
        ]
        if not all(pair):
            continue  # one side has since been corrected or removed
        if person_id:
            involved = set()
            for fact in pair:
                involved |= {p.id for p in getattr(fact, "people", [])}
                involved |= {
                    getattr(fact, name, None)
                    for name in ("person_id", "counterpart_person_id", "recommended_by_person_id")
                }
            if person_id not in involved:
                continue
        a, b = describe(db, pair, today)
        conflicts.append({"conflict_id": row.id, "field": row.field, "a": a, "b": b})
    return {"found": bool(conflicts), "conflicts": conflicts}


def search_entries(
    db: Session,
    user_id: uuid.UUID,
    query: str,
    start: dt.date | None = None,
    end: dt.date | None = None,
    person_id: int | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    today = today or dates.today()
    entries = search.hybrid_search(db, user_id, query, start, end, person_id)
    ids = [entry.id for entry in entries]
    facts: dict[int, list[dict]] = {entry_id: [] for entry_id in ids}
    if ids:
        for model in FACT_MODELS.values():
            rows = db.scalars(select(model).where(model.entry_id.in_(ids), current(model))).all()
            for item in describe(db, rows, today):
                facts[item["entry_id"]].append(item)
    results = [
        {
            "entry_id": entry.id,
            "recorded_on": dates.local_date(entry.recorded_at).isoformat(),
            "recorded_weekday": dates.local_date(entry.recorded_at).strftime("%A"),
            "original_text": entry.raw_text,
            "current_facts": facts[entry.id],  # reflect corrections, which the original text does not
        }
        for entry in entries
    ]
    return {"found": bool(results), "results": results}


def _mentions_person(fact, person_id: int) -> bool:
    if isinstance(fact, Event):
        return any(p.id == person_id for p in fact.people)
    columns = ("person_id", "counterpart_person_id", "recommended_by_person_id")
    return any(getattr(fact, column, None) == person_id for column in columns)


def fact_history(
    db: Session,
    user_id: uuid.UUID,
    person_id: int | None = None,
    query: str | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    """F4 (A4): what the user originally said, and every later change, oldest first.

    Facts are versioned (R4): a correction is a new row that supersedes the old one, so the first version
    is what was first recorded. An edited entry keeps its earlier texts in entry_revisions.
    """
    today = today or dates.today()
    entry_ids = None
    if query:
        entry_ids = {entry.id for entry in search.hybrid_search(db, user_id, query, person_id=person_id)}
    changed = []
    for model in FACT_MODELS.values():
        rows = select(model).where(model.user_id == user_id, model.version > 1, current(model))
        if entry_ids is not None:
            rows = rows.where(model.entry_id.in_(entry_ids or {-1}))
        for fact in db.scalars(rows.order_by(model.id)):
            if person_id is not None and not _mentions_person(fact, person_id):
                continue
            chain = [fact]
            while chain[-1].supersedes_id and len(chain) < 20:
                older = db.get(model, chain[-1].supersedes_id)
                if older is None or older.user_id != user_id:
                    break
                chain.append(older)
            chain.reverse()
            versions = []
            for row, item in zip(chain, describe(db, chain, today), strict=True):
                versions.append({
                    "version": row.version,
                    "changed_on": dates.local_date(row.created_at).isoformat() if row.version > 1 else None,
                    "change_reason": row.change_reason,
                    "said": row.source_span,
                    **item,
                })
            changed.append({"original": versions[0], "now": versions[-1], "changes": len(chain) - 1,
                            "all_versions": versions})
    edited = select(Entry).where(Entry.user_id == user_id, Entry.id.in_(select(EntryRevision.entry_id)))
    if entry_ids is not None:
        edited = edited.where(Entry.id.in_(entry_ids or {-1}))
    if person_id is not None:
        fact_entries = {change["now"]["entry_id"] for change in changed}
        named = select(Mention.entry_id).where(Mention.person_id == person_id)
        edited = edited.where(Entry.id.in_(named) | Entry.id.in_(fact_entries or {-1}))
    edits = []
    for entry in db.scalars(edited.order_by(Entry.recorded_at.desc()).limit(MAX_ROWS)):
        first = db.scalar(
            select(EntryRevision.raw_text).where(EntryRevision.entry_id == entry.id).order_by(EntryRevision.id)
        )
        edits.append({
            "entry_id": entry.id,
            "recorded_on": dates.local_date(entry.recorded_at).isoformat(),
            "originally_said": first,
            "text_now": entry.raw_text,
        })
    return {"found": bool(changed or edits), "changed_facts": changed[:MAX_ROWS], "edited_entries": edits}


# ---------- What the model sees ----------


def _declare(name: str, description: str, /, *required: str, **properties: dict) -> types.FunctionDeclaration:
    schema = {"type": "object", "properties": properties, "required": list(required)}
    return types.FunctionDeclaration(name=name, description=description, parameters_json_schema=schema)


_PERSON = {"type": "integer", "description": "A person_id returned by a tool, usually resolve_person"}
_START = {"type": "string", "description": "First day: a date returned by resolve_time_range"}
_END = {"type": "string", "description": "Last day, inclusive: a date returned by resolve_time_range"}

DECLARATIONS = [
    _declare(
        "resolve_time_range",
        "Turn the question's time words into exact dates. Call this before passing any date to another tool.",
        "phrase",
        phrase={"type": "string", "description": "Copied word for word from the question, e.g. 'before March'"},
    ),
    _declare(
        "resolve_person",
        "Find the person a name refers to. Call this before any tool that takes person_id.",
        "name",
        name={"type": "string", "description": "The name as written in the question"},
    ),
    _declare(
        "last_seen",
        "The last time the user was with a person.",
        "person_id",
        person_id=_PERSON,
        before=_END,
    ),
    _declare(
        "list_meetings",
        "Events, past, planned and tentative (meetings, visits, trips, occasions), with their type and modality. "
        "Omit person_id for events with anyone.",
        person_id=_PERSON,
        start=_START,
        end=_END,
    ),
    _declare(
        "count_meetings",
        "How many meetings with a person actually happened.",
        "person_id",
        person_id=_PERSON,
        start=_START,
        end=_END,
    ),
    _declare("get_important_dates", "A person's birthday and other yearly dates.", "person_id", person_id=_PERSON),
    _declare(
        "next_occurrence",
        "Upcoming yearly dates, soonest first, with days remaining. Omit person_id for everyone.",
        person_id=_PERSON,
        kind={"type": "string", "enum": ["birthday", "anniversary", "other"]},
        start=_START,
        end=_END,
    ),
    _declare(
        "list_commitments",
        "Things the user owes others or others owe the user.",
        state={"type": "string", "enum": ["open", "done", "cancelled"], "description": "'open' for what is due"},
        direction={"type": "string", "enum": ["i_owe", "owed_to_me"]},
        person_id=_PERSON,
        due_before=_END,
    ),
    _declare("get_person_profile", "An overview of one person.", "person_id", person_id=_PERSON),
    _declare("list_conflicts", "Saved facts that contradict each other.", person_id=_PERSON),
    _declare(
        "search_entries",
        "Search entries by meaning and keywords, for descriptive or fuzzy questions.",
        "query",
        query={"type": "string"},
        start=_START,
        end=_END,
        person_id=_PERSON,
    ),
    _declare(
        "fact_history",
        "What the user originally said and how it was corrected since: first and later versions of changed "
        "facts, and the first text of edited entries. For 'what did I originally say', 'what did I say before I "
        "changed it', 'was it always'. Omit both arguments for every change.",
        person_id=_PERSON,
        query={"type": "string", "description": "Words for the topic, e.g. 'Ayesha birthday'"},
    ),
]
ALL_TOOLS = frozenset(d.name for d in DECLARATIONS)
NEUTRAL = frozenset({"resolve_time_range", "resolve_person"})
MODE_TOOLS = {
    "agent": ALL_TOOLS,
    "sql_only": ALL_TOOLS - {"search_entries", "fact_history"},  # the A3 baselines, unchanged
    "rag_only": NEUTRAL | {"search_entries"},
}


@dataclass
class Turn:
    """What is known while answering one question. Plain values, so a rollback cannot expire them."""

    question: str
    now: dt.datetime
    mode: str = "agent"
    anchors: list = field(default_factory=list)
    allowed_dates: set[str] = field(default_factory=set)
    allowed_people: set[int] = field(default_factory=set)
    entries: set[int] = field(default_factory=set)
    facts: set[str] = field(default_factory=set)

    @property
    def today(self) -> dt.date:
        return dates.local_date(self.now)


def _time_range(turn: Turn, phrase: str) -> dict:
    question, said = turn.question, re.escape(phrase)
    if not phrase or not re.search(rf"(?<!\w){said}(?!\w)", question, re.IGNORECASE):
        raise ValueError("phrase must be copied word for word from the question")
    # "before March" may arrive as just "March", which would count March itself.
    if match := re.search(rf"\b(since|after|before) (?:the )?{said}(?!\w)", question, re.IGNORECASE):
        phrase = f"{match[1]} {phrase}"
    forward = re.search(
        r"\b(?:due|upcoming|coming|owe|will|when is|when's|do i have|planned|aa rah[aie]|kab hai|karna hai|agl[aie]y?)\b"
        r"|\bnext\b(?! to\b)",
        question,
        re.IGNORECASE
    )
    prefer = "future" if forward else dates.infer_direction(question)
    found = dates.resolve_time_range(phrase, turn.now, prefer, turn.anchors)
    if not found:
        return {"resolved": False, "reason": f"{phrase!r} has no exact dates (vague, or an anchor with no date)"}
    start, end = (day.isoformat() if day else None for day in found)
    turn.allowed_dates.update(day for day in (start, end) if day)
    return {"resolved": True, "start": start, "end": end}


def _one_tool(db: Session, user_id: uuid.UUID, turn: Turn, call) -> dict:
    try:
        with record_call(f"tool:{call.name}", prompt_version=PROMPT_VERSION):
            return run_tool(db, user_id, turn, call.name, call.args or {})
    except ValueError as error:
        return {"error": str(error)}
    except Exception:
        log.exception("tool %s failed", call.name)
        return {"error": "the tool failed"}
    finally:
        db.rollback()  # tools only read: release the connection before the next model call


def run_tools(db: Session, user_id: uuid.UUID, turn: Turn, calls: list) -> list[dict]:
    """Results in call order. Calls of one model turn cannot depend on each other (the model has not seen
    any of their results yet), so on Postgres they run at once, each on its own read-only session."""
    if len(calls) < 2 or db.get_bind().dialect.name != "postgresql":
        return [_one_tool(db, user_id, turn, call) for call in calls]

    def alone(call) -> dict:
        with Session(db.get_bind()) as own:
            return _one_tool(own, user_id, turn, call)

    with ThreadPoolExecutor(max_workers=len(calls), thread_name_prefix="tool") as pool:
        results = list(pool.map(alone, calls))
    # A call checked before an earlier call's results were known (a person id or a date it unlocks) may
    # have been refused. Run any failed call again after the earlier ones, as one at a time would have.
    for index in range(1, len(calls)):
        if results[index].get("error"):
            for earlier in results[:index]:
                turn.allowed_people.update(_values(earlier, "person_id"))
            results[index] = _one_tool(db, user_id, turn, calls[index])
    return results


def run_tool(db: Session, user_id: uuid.UUID, turn: Turn, name: str, args: dict) -> dict:
    """Check the model's arguments, then call the tool."""
    if name not in MODE_TOOLS[turn.mode]:
        raise ValueError(f"{name} is not available")

    def text(key: str) -> str:
        if value := str(args.get(key) or "").strip():
            return value
        raise ValueError(f"{key} is required")

    def day(key: str) -> dt.date | None:
        value = args.get(key)
        if not value:
            return None
        if value not in turn.allowed_dates:
            raise ValueError(f"{key} must be a date returned by resolve_time_range")
        return dt.date.fromisoformat(value)

    def person(required: bool = False) -> int | None:
        value = args.get("person_id")
        if value is None and not required:
            return None
        if value is None or int(value) not in turn.allowed_people:
            raise ValueError("person_id must come from resolve_person")
        return int(value)

    def choice(key: str, *allowed: str) -> str | None:
        value = args.get(key) or None
        if value and value not in allowed:
            raise ValueError(f"{key} must be one of {allowed}")
        return value

    if name == "resolve_time_range":
        return _time_range(turn, text("phrase"))
    if name == "resolve_person":
        return resolve_person(db, user_id, text("name"), turn.question)

    now = {"today": turn.today}
    if name == "last_seen":
        return last_seen(db, user_id, person(True), day("before"), **now)
    if name == "list_meetings":
        return list_meetings(db, user_id, person(), day("start"), day("end"), **now)
    if name == "count_meetings":
        return count_meetings(db, user_id, person(True), day("start"), day("end"), **now)
    if name == "get_important_dates":
        return get_important_dates(db, user_id, person(True), **now)
    if name == "next_occurrence":
        kind = choice("kind", "birthday", "anniversary", "other")
        return next_occurrence(db, user_id, person(), kind, day("start"), day("end"), **now)
    if name == "list_commitments":
        state = choice("state", "open", "done", "cancelled")
        direction = choice("direction", "i_owe", "owed_to_me")
        return list_commitments(db, user_id, state, direction, person(), day("due_before"), **now)
    if name == "get_person_profile":
        return get_person_profile(db, user_id, person(True), **now)
    if name == "list_conflicts":
        return list_conflicts(db, user_id, person(), **now)
    if name == "fact_history":
        return fact_history(db, user_id, person(), str(args.get("query") or "").strip() or None, **now)
    return search_entries(db, user_id, text("query"), day("start"), day("end"), person(), **now)


# ---------- Loop ----------


def _values(value, key: str) -> Iterator:
    if isinstance(value, dict):
        if value.get(key) is not None:
            yield value[key]
        for child in value.values():
            yield from _values(child, key)
    elif isinstance(value, list):
        for child in value:
            yield from _values(child, key)


_CITATION = re.compile(r"\[\s*entr(?:y|ies)\b[^\]]*\]", re.IGNORECASE)


_MONTHS = "|".join(calendar.month_name[1:])
_DAYS = "|".join(calendar.day_name)
_DATED = re.compile(rf"\b({_DAYS})(,? (?:the )?)(\d{{1,2}})((?:st|nd|rd|th)? (?:of )?)({_MONTHS})(,? )(\d{{4}})\b")
_MISSING = re.compile(
    r"\b(?:(?:is|are|was|were|isn't|aren't|wasn't) ?(?:not|n't)? ?(?:recorded|mentioned|specified|saved)"
    r"|not (?:in your entries|recorded|mentioned|specified)|no record of|(?:do not|don't) (?:have|know|mention|say)"
    r"|entries (?:do not|don't) |(?:recorded|entries mein|entry mein) nahi|maloom nahi)",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"\bnot\b|n't\b|\bno\b|\bnahi\b", re.IGNORECASE)


def fix_weekdays(answer: str) -> str:
    """R1: a weekday beside a full date is the calendar's, whatever the model wrote."""

    def right(match: re.Match) -> str:
        try:
            day = dt.date(int(match[7]), list(calendar.month_name).index(match[5]), int(match[3]))
        except ValueError:
            return match[0]
        return day.strftime("%A") + "".join(match.group(2, 3, 4, 5, 6, 7))

    return _DATED.sub(right, answer)


def admits_a_gap(answer: str) -> bool:
    """An answer that says part of it is missing is a partial answer, marker or not (R7)."""
    return any(_MISSING.search(s) and _NEGATED.search(s) for s in re.split(r"(?<=[.!?])\s+|\n", answer))


def keep_valid_citations(answer: str, evidence: set[int]) -> tuple[str, list[int]]:
    """SPEC 7.4: citations that did not come from a tool result are dropped."""
    kept: list[int] = []

    def rewrite(match: re.Match) -> str:
        ids = [int(number) for number in re.findall(r"\d+", match[0])]
        valid = [i for i in dict.fromkeys(ids) if i in evidence]
        kept.extend(valid)
        return " ".join(f"[entry:{i}]" for i in valid)

    cleaned = _CITATION.sub(rewrite, answer)
    cleaned = re.sub(r"[ \t]+([.,;!?])", r"\1", re.sub(r"[ \t]{2,}", " ", cleaned)).strip()
    return cleaned, list(dict.fromkeys(kept))


def route_of(used: list[str], mode: str) -> str:
    rag = "search_entries" in used
    sql = any(name in ALL_TOOLS - NEUTRAL - {"search_entries"} for name in used)
    if rag and sql:
        return "both"
    return "rag" if rag or (not sql and mode == "rag_only") else "sql"


def log_route(mode: str, route: str, used: list[str], latency_ms: int, version: str) -> None:
    """One row per answer: route, tools in order and total latency (SPEC 7.4)."""
    log.info("ask mode=%s route=%s tools=%s latency_ms=%s", mode, route, ",".join(used), latency_ms)
    with record_call(f"ask:{mode}:{route}:{','.join(used)}", prompt_version=version) as stats:
        stats.latency_ms = latency_ms


def _config(mode: str, calling: str) -> types.GenerateContentConfig:
    tool = types.Tool(function_declarations=[d for d in DECLARATIONS if d.name in MODE_TOOLS[mode]])
    return types.GenerateContentConfig(
        system_instruction=llm.load_prompt(PROMPT_VERSION),
        tools=[tool],
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=calling)),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        temperature=0,
    )


def _label(person: dict) -> str:
    extra = person["disambiguator"]
    return f"{person['name']} ({extra})" if extra else person["name"]


_DISAGREE = {"day": "date", "month": "date", "event_date": "date", "event_time": "time", "state": "status"}


def _summary(fact: dict) -> str:
    """One side of a conflict, in words."""

    def day_text(iso: str) -> str:
        day = dt.date.fromisoformat(iso)
        return f"{day:%A} {day.day} {day:%B %Y}"

    if "date_text" in fact:
        who = f"{fact['person']['name']}'s " if fact.get("person") else ""
        return f"{who}{fact['kind']} on {fact['date_text']}"
    text = f'"{fact.get("description") or fact.get("title") or fact.get("name") or fact.get("item")}"'
    if iso := fact.get("date") or fact.get("due_date"):
        text += f" on {day_text(iso)}"
    if fact.get("time"):
        text += f" at {fact['time']}"
    if fact.get("state"):
        text += f" ({fact['state']})"
    return text


def answer_question(
    db: Session,
    user_id: uuid.UUID,
    question: str,
    mode: str = "agent",
    *,
    now: dt.datetime | None = None,
    gate: Callable[[], bool] | None = None,
) -> dict | None:
    """The answer, or None if `gate` (asked after the first model call, before any tool) says to stop."""
    started = time.perf_counter()
    model = get_settings().gemini_model
    anchors = [
        SimpleNamespace(name=a.name, aliases=list(a.aliases or []), date=a.date)
        for a in db.scalars(select(UserAnchor).where(UserAnchor.user_id == user_id))
    ]
    db.rollback()  # read-only: release the connection before the model call
    turn = Turn(question, now or dt.datetime.now(dt.timezone.utc), mode, anchors)
    history = [types.Content(role="user", parts=[types.Part(text=question)])]
    used: list[str] = []
    nudged = False

    def respond(answer_type: str, answer: str, cited=(), options=()) -> dict:
        route = route_of(used, mode)
        latency_ms = round((time.perf_counter() - started) * 1000)
        log_route(mode, route, used, latency_ms, PROMPT_VERSION)
        return {
            "intent": "question",  # corrections never reach the agent, see services/conversation.py
            "answer": answer,
            "answer_type": answer_type,
            "citations": list(cited),
            "tools_used": used,
            "route": route,
            "latency_ms": latency_ms,
            "correction": None,
            "options": list(options),
        }

    for step in range(MAX_TOOL_CALLS + 3):
        calling = "ANY" if step == 0 else "NONE" if len(used) >= MAX_TOOL_CALLS else "AUTO"
        with record_call("agent", model=model, prompt_version=PROMPT_VERSION) as stats:
            response = llm.generate(stats, history, _config(mode, calling))
        if step == 0 and gate is not None and not gate():
            return None
        if not response.candidates or not response.candidates[0].content:
            break
        content = response.candidates[0].content
        history.append(content)  # unchanged: it carries the thought signatures

        if calls := response.function_calls:
            replies = []
            allowed = max(0, MAX_TOOL_CALLS - len(used))
            before = len(used)
            used.extend(call.name for call in calls[:allowed])
            results = run_tools(db, user_id, turn, calls[:allowed])
            results += [{"error": "tool limit reached, answer with what you have"}] * (len(calls) - allowed)
            for index, (call, result) in enumerate(zip(calls, results, strict=True)):
                if result.get("status") == "ambiguous":
                    del used[before + index + 1 :]  # as if the later calls of this turn never ran
                    # R5: ask, whatever the model would have picked.
                    options = result["options"]
                    labels = [_label(option) for option in options]
                    if len(labels) == 1:
                        question_back = f"Did you mean {labels[0]}?"
                    else:
                        question_back = f"Which {result['asked']}: {', '.join(labels[:-1])} or {labels[-1]}?"
                    refs = [
                        {"id": o["person_id"], "display_name": o["name"], "disambiguator": o["disambiguator"]}
                        for o in options
                    ]
                    return respond("clarify", question_back, options=refs)
                turn.allowed_people.update(_values(result, "person_id"))
                turn.facts.update(_values(result, "fact"))
                ids = set(_values(result, "entry_id"))
                turn.entries.update(ids)
                reply = types.FunctionResponse(
                    id=call.id, name=call.name, response={**result, "entry_ids": sorted(ids)}
                )
                replies.append(types.Part(function_response=reply))
            history.append(types.Content(role="user", parts=replies))
            continue

        answer = (response.text or "").strip()
        if not answer or not turn.entries:
            break
        partial = PARTIAL in answer.lower()
        if not partial and NO_EVIDENCE.lower() in answer.replace("’", "'").lower():
            break
        answer, cited = keep_valid_citations(re.sub(re.escape(PARTIAL), "", answer, flags=re.IGNORECASE), turn.entries)
        if cited:
            answer = fix_weekdays(answer)
            answer_type = "partial" if partial or admits_a_gap(answer) else "full"
            touched = [
                c
                for c in list_conflicts(db, user_id, today=turn.today)["conflicts"]
                if {c["a"]["fact"], c["b"]["fact"]} & turn.facts
                and {c["a"]["entry_id"], c["b"]["entry_id"]} & set(cited)
            ]
            for conflict in touched:
                # R6: code shows both values, whichever one the model chose to mention.
                a, b = conflict["a"], conflict["b"]
                answer += (
                    f"\nYour entries disagree on the {_DISAGREE.get(conflict['field'], conflict['field'])}: "
                    f"{_summary(a)} [entry:{a['entry_id']}] vs {_summary(b)} [entry:{b['entry_id']}]."
                )
                cited = list(dict.fromkeys([*cited, a["entry_id"], b["entry_id"]]))
                answer_type = "conflict"
            shown = citations(db, user_id, cited)
            db.rollback()
            return respond(answer_type, answer, shown)
        if nudged:
            break
        nudged = True
        reminder = (
            "Rewrite your answer citing entry ids from the tool results as [entry:ID]. "
            f"If they do not answer the question, reply exactly: {NO_EVIDENCE}"
        )
        history.append(types.Content(role="user", parts=[types.Part(text=reminder)]))
    return respond("unknown", NO_EVIDENCE)


def citations(db: Session, user_id: uuid.UUID, ids: list[int]) -> list[dict]:
    by_id = {e.id: e for e in db.scalars(select(Entry).where(Entry.user_id == user_id, Entry.id.in_(ids)))}
    return [
        {"entry_id": i, "recorded_at": by_id[i].recorded_at, "snippet": (by_id[i].raw_text or "")[:240]}
        for i in ids
        if i in by_id
    ]
