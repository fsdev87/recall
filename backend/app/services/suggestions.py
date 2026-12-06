"""Calendar suggestions (SPEC 6.9). Decides what to offer. Never calls the calendar (R3)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CalendarSuggestion, Commitment, Event, ImportantDate, ScreenshotItem
from app.services import dates, facts

EVENT_CATEGORIES = ("event_poster", "invitation", "ticket", "appointment")
WAITING = ("suggested", "failed")
_CONTENT = ("title", "start_date", "start_time", "all_day", "recurrence")


def qualifies(fact) -> bool:
    """Never tentative events, wishes or unresolved dates. The caller checks that the fact is kept."""
    if isinstance(fact, Event):
        return fact.modality == "planned" and fact.event_date is not None
    if isinstance(fact, Commitment):
        return fact.state == "open" and fact.due_date is not None
    if isinstance(fact, ImportantDate):
        return bool(fact.month and fact.day)
    if isinstance(fact, ScreenshotItem):
        return fact.category in EVENT_CATEGORIES and fact.event_date is not None
    return False


def content(fact) -> dict:
    """What the calendar event would say."""
    if isinstance(fact, Event):
        title = fact.description[:1].upper() + fact.description[1:]
        absent = [p.display_name for p in fact.people if p.display_name.casefold() not in title.casefold()]
        if absent:
            title += f" with {', '.join(sorted(absent))}"
        return {
            "title": title,
            "start_date": fact.event_date,
            "start_time": fact.event_time,
            "all_day": fact.event_time is None,
            "recurrence": None,
        }
    if isinstance(fact, Commitment):
        who = fact.counterpart.display_name if fact.counterpart else None
        if fact.direction == "i_owe":
            title = f"Due: {fact.description}" + (f" ({who})" if who else "")
        else:
            title = f"Expected{f' from {who}' if who else ''}: {fact.description}"
        return {"title": title, "start_date": fact.due_date, "start_time": None, "all_day": True, "recurrence": None}

    person = fact.person
    name = person.display_name if person else "Someone"
    if person and person.disambiguator:
        name += f" ({person.disambiguator})"
    kind = "special day" if fact.kind == "other" else fact.kind
    # 29 February becomes the last day of February, so it still shows up in common years.
    day = -1 if (fact.month, fact.day) == (2, 29) else fact.day
    return {
        "title": f"{name}'s {kind}",
        "start_date": dates.next_occurrence(fact.month, fact.day, dates.today()),
        "start_time": None,
        "all_day": True,
        "recurrence": f"RRULE:FREQ=YEARLY;BYMONTH={fact.month};BYMONTHDAY={day}",
    }


def _same(row: CalendarSuggestion, wanted: dict) -> bool:
    fields = _CONTENT
    if wanted["recurrence"]:
        fields = ("title", "recurrence")  # the next occurrence moves every year, the event does not
    return all(getattr(row, name) == wanted[name] for name in fields)


def written(rows: list[CalendarSuggestion]) -> CalendarSuggestion | None:
    """The suggestion that last wrote the calendar event, if the event still exists."""
    done = [row for row in rows if row.calendar_event_id and row.decided_at and row.status in ("created", "stale")]
    if not done:
        return None
    last = max(done, key=lambda row: (row.decided_at.replace(tzinfo=None), row.id))
    return None if last.action == "delete" else last


def sync(db: Session, fact) -> None:
    """Bring the suggestions of a fact, whatever its version, in line with the version now in force."""
    if not isinstance(fact, (Event, Commitment, ImportantDate)):
        return
    versions = facts.lineage(db, fact)
    fact_type = facts.TYPE_OF[type(fact)]
    live = next((f for f in reversed(versions) if f.status == "confirmed"), None)
    wanted = content(live) if live is not None and qualifies(live) else None
    rows = db.scalars(
        select(CalendarSuggestion)
        .where(
            CalendarSuggestion.user_id == fact.user_id,
            CalendarSuggestion.source_fact_type == fact_type,
            CalendarSuggestion.source_fact_id.in_([version.id for version in versions]),
        )
        .order_by(CalendarSuggestion.id)
    ).all()
    event = written(rows)

    if wanted:
        if event and _same(event, wanted):
            _make_stale(db, rows)  # the calendar is already right
            return
        offered = [row for row in rows if row.status in WAITING and row.action != "delete" and _same(row, wanted)]
        if offered:
            offered[-1].source_fact_id = live.id
            db.flush()
            return
        if rows and rows[-1].status == "dismissed" and rows[-1].action != "delete" and _same(rows[-1], wanted):
            return  # the user already said no to exactly this
        if not rows and _already_offered(db, fact.user_id, fact_type, wanted):
            return
        _make_stale(db, rows, event)
        _add(db, live, fact_type, "update" if rows else "create", wanted, event)
        return

    # Something that has happened stays in the calendar as it was.
    if not event or (isinstance(live, Event) and live.modality == "happened"):
        _make_stale(db, rows)
        return
    if any(row.status in WAITING and row.action == "delete" for row in rows):
        return
    _make_stale(db, rows, event)
    kept = {name: getattr(event, name) for name in _CONTENT}
    _add(db, live if live is not None else versions[-1], fact_type, "delete", kept, event)


def _make_stale(db: Session, rows: list, event: CalendarSuggestion | None = None) -> None:
    for row in rows:
        if row.status in WAITING or (event is not None and row.id == event.id):
            row.status = "stale"
    db.flush()


def _add(db: Session, fact, fact_type: str, action: str, wanted: dict, event: CalendarSuggestion | None) -> None:
    db.add(
        CalendarSuggestion(
            user_id=fact.user_id,
            entry_id=fact.entry_id,
            source_fact_type=fact_type,
            source_fact_id=fact.id,
            action=action,
            status="suggested",
            calendar_event_id=event.calendar_event_id if event else None,
            **wanted,
        )
    )
    db.flush()


def _already_offered(db: Session, user_id: uuid.UUID, fact_type: str, wanted: dict) -> bool:
    """Two entries stating one birthday make one event, not two."""
    rows = db.scalars(
        select(CalendarSuggestion).where(
            CalendarSuggestion.user_id == user_id,
            CalendarSuggestion.source_fact_type == fact_type,
            CalendarSuggestion.action != "delete",
            CalendarSuggestion.status.in_(("suggested", "failed", "created")),
            CalendarSuggestion.title == wanted["title"],
        )
    )
    return any(_same(row, wanted) for row in rows)
