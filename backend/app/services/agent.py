"""Question agent.

The model picks a tool and words the answer. The tools below are plain functions over SQL and do
all the counting and date arithmetic. Date arguments from the model must be words from the
question; they are resolved here, in code.
"""

import datetime as dt
import logging
import re
import uuid
from collections.abc import Iterator

from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Birthday, Entry, Event, Promise, event_people
from app.services import dates, llm, search
from app.services.calls import record_call
from app.services.people import find_person

log = logging.getLogger("recall.agent")

PROMPT_VERSION = "agent_v2"
NO_EVIDENCE = "I don't know based on your entries."
MAX_STEPS = 6
MAX_ROWS = 50

# ---------- Tools ----------


def _undated_note(resolved: dt.date | None, phrase: str | None, recorded_at: dt.datetime) -> str | None:
    """What the model sees of a date phrase: nothing if it resolved, otherwise who said it when.

    Passing "last Tuesday" through as it is gets repeated back weeks later, when it is false.
    """
    if resolved or not phrase:
        return None
    return f'no exact date; on {dates.local_date(recorded_at).isoformat()} you said "{phrase}"'


def _meetings(db: Session, user_id: uuid.UUID, person_id: int, today: dt.date) -> list[dict]:
    """Events with this person that have already happened, newest first."""
    rows = db.execute(
        select(Event, Entry.recorded_at)
        .join(event_people, event_people.c.event_id == Event.id)
        .join(Entry, Entry.id == Event.entry_id)
        .where(Event.user_id == user_id, event_people.c.person_id == person_id)
    ).all()
    meetings = []
    for event, recorded_at in rows:
        planned = dates.infer_direction(event.source_span) == "future"
        when, estimated = event.event_date, False
        if when:
            if when > today or (when == today and planned):
                continue
        elif planned:
            continue
        elif not event.date_phrase:
            # "Had lunch with Ali" with no time given: use the day it was recorded, and say so.
            when, estimated = dates.local_date(recorded_at), True
        meetings.append(
            {
                "entry_id": event.entry_id,
                "description": event.description,
                "date": when.isoformat() if when else None,
                "undated_note": _undated_note(when, event.date_phrase, recorded_at),
                "date_is_recording_day": estimated,
            }
        )
    return sorted(meetings, key=lambda m: m["date"] or "", reverse=True)


def last_seen(db: Session, user_id: uuid.UUID, person_name: str, *, today: dt.date | None = None) -> dict:
    person = find_person(db, user_id, person_name)
    if not person:
        return {"found": False}
    today = today or dates.today()
    for meeting in _meetings(db, user_id, person.id, today):
        if meeting["date"]:
            days_ago = (today - dt.date.fromisoformat(meeting["date"])).days
            return {"found": True, "person": person.canonical_name, "days_ago": days_ago, **meeting}
    return {"found": False, "person": person.canonical_name}


def count_meetings(
    db: Session,
    user_id: uuid.UUID,
    person_name: str,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    *,
    today: dt.date | None = None,
) -> dict:
    person = find_person(db, user_id, person_name)
    if not person:
        return {"found": False, "count": 0}
    meetings = _meetings(db, user_id, person.id, today or dates.today())
    if start_date or end_date:
        low, high = (start_date or dt.date.min).isoformat(), (end_date or dt.date.max).isoformat()
        meetings = [m for m in meetings if m["date"] and low <= m["date"] <= high]
    return {
        "found": bool(meetings),
        "person": person.canonical_name,
        "count": len(meetings),
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "meetings": meetings[:MAX_ROWS],
    }


def list_open_promises(
    db: Session, user_id: uuid.UUID, person_name: str | None = None, *, today: dt.date | None = None
) -> dict:
    today = today or dates.today()
    query = (
        select(Promise, Entry.recorded_at)
        .join(Entry, Entry.id == Promise.entry_id)
        .where(Promise.user_id == user_id, Promise.status == "open")
    )
    if person_name:
        person = find_person(db, user_id, person_name)
        if not person:
            return {"found": False, "count": 0}
        query = query.where(Promise.to_person_id == person.id)
    rows = db.execute(query.order_by(Promise.due_date.asc().nulls_last(), Promise.id)).all()
    return {
        "found": bool(rows),
        "count": len(rows),
        "promises": [
            {
                "entry_id": p.entry_id,
                "description": p.description,
                "to_person": p.to_person.canonical_name if p.to_person else None,
                "due_date": p.due_date.isoformat() if p.due_date else None,
                "undated_note": _undated_note(p.due_date, p.date_phrase, recorded_at),
                "days_until_due": (p.due_date - today).days if p.due_date else None,
                "overdue": bool(p.due_date and p.due_date < today),
            }
            for p, recorded_at in rows[:MAX_ROWS]
        ],
    }


def get_upcoming_birthdays(
    db: Session, user_id: uuid.UUID, days: int = 365, *, starting_in: int = 0, today: dt.date | None = None
) -> dict:
    today = today or dates.today()
    upcoming = []
    for birthday in db.scalars(select(Birthday).where(Birthday.user_id == user_id)):
        when = dates.next_birthday(birthday.month, birthday.day, today)
        days_until = (when - today).days
        if starting_in <= days_until <= days:
            upcoming.append(
                {
                    "entry_id": birthday.entry_id,
                    "person": birthday.person.canonical_name,
                    "date": when.isoformat(),
                    "weekday": when.strftime("%A"),
                    "days_until": days_until,
                }
            )
    upcoming.sort(key=lambda b: b["days_until"])
    return {"found": bool(upcoming), "count": len(upcoming), "birthdays": upcoming}


def search_entries(db: Session, user_id: uuid.UUID, query: str) -> dict:
    entries = search.hybrid_search(db, user_id, query)
    results = []
    for entry in entries:
        # Include resolved dates so the model never has to work out what "tomorrow" meant.
        results.append(
            {
                "entry_id": entry.id,
                "recorded_on": dates.local_date(entry.recorded_at).isoformat(),
                "transcript": entry.transcript,
                "events": [
                    {"description": e.description, "date": e.event_date.isoformat() if e.event_date else None}
                    for e in entry.events
                ],
                "promises": [
                    {"description": p.description, "due_date": p.due_date.isoformat() if p.due_date else None}
                    for p in entry.promises
                ],
                "birthdays": [
                    {"person": b.person.canonical_name, "month": b.month, "day": b.day} for b in entry.birthdays
                ],
            }
        )
    return {"found": bool(results), "results": results}


# ---------- What the model sees ----------


def _declare(name: str, description: str, properties: dict[str, str], *required: str) -> types.FunctionDeclaration:
    schema = {
        "type": "object",
        "properties": {key: {"type": "string", "description": text} for key, text in properties.items()},
        "required": list(required),
    }
    return types.FunctionDeclaration(name=name, description=description, parameters_json_schema=schema)


_PHRASE = "copied word for word from the question, never a computed date"
TOOLS = types.Tool(
    function_declarations=[
        _declare(
            "last_seen",
            "The last time the user was with a person.",
            {"person_name": "The person's name"},
            "person_name",
        ),
        _declare(
            "count_meetings",
            "How many times the user was with a person, optionally within a period.",
            {
                "person_name": "The person's name",
                "start_date": f"Start, or the whole period ('last month', 'since March'), {_PHRASE}. Omit for all time.",
                "end_date": f"End, only if the question gives a separate one, {_PHRASE}.",
            },
            "person_name",
        ),
        _declare(
            "list_open_promises",
            "Promises the user has made and not yet kept.",
            {"person_name": "Only promises to this person. Omit for all."},
        ),
        _declare(
            "get_upcoming_birthdays",
            "Upcoming birthdays with exact dates and days remaining.",
            {"days": f"A number of days or a period ('30', 'next week'), {_PHRASE}. Omit for the next year."},
        ),
        _declare(
            "search_entries",
            "Search all entries by meaning and keywords.",
            {"query": "What to look for"},
            "query",
        ),
    ]
)


def run_tool(db: Session, user_id: uuid.UUID, question: str, name: str, args: dict, now: dt.datetime) -> dict:
    """Validate the model's arguments, resolve date phrases, then call the tool."""

    def said(key: str) -> str | None:
        value = str(args.get(key) or "").strip()
        if value and not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", question, re.IGNORECASE):
            raise ValueError(f"{key} must be copied word for word from the question; omit it if none was given")
        return value or None

    def period(phrase: str, prefer: dates.Prefer) -> tuple[dt.date, dt.date]:
        if found := dates.resolve_period(phrase, now, prefer):
            return found
        raise ValueError(f"could not understand the period {phrase!r}; use search_entries instead")

    def required(key: str) -> str:
        if value := str(args.get(key) or "").strip():
            return value
        raise ValueError(f"{key} is required")

    today = dates.local_date(now)
    if name == "last_seen":
        return last_seen(db, user_id, required("person_name"), today=today)
    if name == "count_meetings":
        first, last = said("start_date"), said("end_date")
        start = end = None
        if first:
            start, end = period(first, "past")
        if last:
            end = period(last, "past")[1]
        if bool(first) != bool(last):
            start, end = _open_ended(question, first or last, start, end, period, today)
        return count_meetings(db, user_id, required("person_name"), start, end, today=today)
    if name == "list_open_promises":
        return list_open_promises(db, user_id, args.get("person_name") or None, today=today)
    if name == "get_upcoming_birthdays":
        days, starting_in = 365, 0
        if phrase := said("days"):
            if phrase.isdecimal():
                days = min(int(phrase), 366)
            elif match := re.fullmatch(r"(\d{1,3}) days?", phrase):
                days = min(int(match[1]), 366)
            else:
                start, end = period(phrase, "future")
                days, starting_in = (end - today).days, max((start - today).days, 0)
        return get_upcoming_birthdays(db, user_id, days, starting_in=starting_in, today=today)
    if name == "search_entries":
        return search_entries(db, user_id, required("query"))
    raise ValueError(f"unknown tool {name}")


def _open_ended(question: str, phrase: str, start, end, period, today: dt.date):
    """ "since/after/before March": the model may copy the phrase with or without that word."""
    words = r"since|after|before"
    bare = re.sub(rf"^(?:{words}) ", "", phrase, flags=re.IGNORECASE)
    match = re.search(rf"\b({words}) (?:the )?{re.escape(bare)}", question, re.IGNORECASE)
    if not match:
        return start, end
    low, high = period(bare, "past")
    if match[1].lower() == "since":
        return low, today
    if match[1].lower() == "after":
        return high + dt.timedelta(days=1), today
    return None, low - dt.timedelta(days=1)


# ---------- Loop ----------


def _entry_ids(value) -> Iterator[int]:
    if isinstance(value, dict):
        if isinstance(value.get("entry_id"), int):
            yield value["entry_id"]
        for child in value.values():
            yield from _entry_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from _entry_ids(child)


def cited_ids(answer: str) -> list[int]:
    ids = []
    for group in re.findall(r"\[\s*entr(?:y|ies)\b[^\]]*\]", answer, re.IGNORECASE):
        ids += [int(number) for number in re.findall(r"\d+", group)]
    return list(dict.fromkeys(ids))


def _config(mode: str) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=llm.load_prompt(PROMPT_VERSION),
        tools=[TOOLS],
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=mode)),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


def answer_question(db: Session, user_id: uuid.UUID, question: str) -> dict:
    model = get_settings().gemini_model
    now = dt.datetime.now(dt.timezone.utc)
    history = [types.Content(role="user", parts=[types.Part(text=question)])]
    evidence: set[int] = set()
    used: list[str] = []
    nudged = False

    def unknown() -> dict:
        return {"answer": NO_EVIDENCE, "citations": [], "tools_used": used}

    for step in range(MAX_STEPS):
        mode = "ANY" if step == 0 else "NONE" if step == MAX_STEPS - 1 else "AUTO"
        with record_call("agent", model=model, prompt_version=PROMPT_VERSION) as stats:
            response = llm.generate(stats, history, _config(mode))
        if not response.candidates or not response.candidates[0].content:
            return unknown()
        content = response.candidates[0].content
        history.append(content)  # unchanged: it carries the thought signatures

        if calls := response.function_calls:
            replies = []
            for call in calls:
                used.append(call.name)
                try:
                    with record_call(f"tool:{call.name}", prompt_version=PROMPT_VERSION):
                        result = run_tool(db, user_id, question, call.name, call.args or {}, now)
                except ValueError as error:
                    result = {"error": str(error)}
                except Exception:
                    log.exception("tool %s failed", call.name)
                    result = {"error": "the tool failed"}
                finally:
                    db.rollback()  # tools only read: release the connection before the next model call
                evidence.update(_entry_ids(result))
                reply = types.FunctionResponse(id=call.id, name=call.name, response=result)
                replies.append(types.Part(function_response=reply))
            history.append(types.Content(role="user", parts=replies))
            continue

        answer = (response.text or "").strip()
        if not answer or not evidence or NO_EVIDENCE.lower() in answer.replace("’", "'").lower():
            return unknown()
        cited = cited_ids(answer)
        if cited and evidence.issuperset(cited):
            return {"answer": answer, "citations": _citations(db, user_id, cited), "tools_used": used}
        if nudged:
            return unknown()
        nudged = True
        reminder = (
            "Rewrite your answer citing entry ids from the tool results as [entry:ID]. "
            f"If they do not answer the question, reply exactly: {NO_EVIDENCE}"
        )
        history.append(types.Content(role="user", parts=[types.Part(text=reminder)]))
    return unknown()


def _citations(db: Session, user_id: uuid.UUID, ids: list[int]) -> list[dict]:
    rows = db.scalars(
        select(Entry).where(Entry.user_id == user_id, Entry.id.in_(ids))
    )
    by_id = {entry.id: entry for entry in rows}
    return [
        {"entry_id": i, "recorded_at": by_id[i].recorded_at, "excerpt": (by_id[i].transcript or "")[:240]}
        for i in ids
        if i in by_id
    ]
