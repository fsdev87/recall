"""What has happened with a person, for "last seen", meeting counts, profiles and review cards."""

import datetime as dt
import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Commitment, Entry, Event, ImportantDate, Mention, event_people
from app.services import dates
from app.services.facts import current


def happened(
    db: Session, user_id: uuid.UUID, person_id: int, today: dt.date
) -> list[tuple[Event, dt.date | None, bool]]:
    """(event, day, day_is_recording_day) for current events with this person that took place, newest first."""
    rows = db.execute(
        select(Event, Entry.recorded_at)
        .join(event_people, event_people.c.event_id == Event.id)
        .join(Entry, Entry.id == Event.entry_id)
        .where(
            Event.user_id == user_id,
            event_people.c.person_id == person_id,
            Event.modality == "happened",
            current(Event),
        )
    ).all()
    found = []
    for event, recorded_at in rows:
        day, estimated = event.event_date, False
        if day is None and not event.date_phrase:
            # "Had lunch with Ali" with no time said: use the recording day, and say that it is one.
            day, estimated = dates.local_date(recorded_at), True
        if day and day > today:
            continue
        found.append((event, day, estimated))
    return sorted(found, key=lambda row: (row[1] or dt.date.min, row[0].id), reverse=True)


def mentions(db: Session, user_id: uuid.UUID, person_id: int) -> list[dict]:
    """Where this person is named, newest first. The split screen picks from these."""
    rows = db.execute(
        select(Mention.id, Mention.entry_id, Mention.surface_text, Mention.source_span, Entry.recorded_at)
        .join(Entry, Entry.id == Mention.entry_id)
        .where(Mention.user_id == user_id, Mention.person_id == person_id)
        .order_by(Entry.recorded_at.desc(), Mention.id.desc())
    )
    return [dict(row._mapping) for row in rows]


def overview(db: Session, user_id: uuid.UUID, person_id: int, today: dt.date, past: list) -> dict:
    """F8 (A4): the richer profile. Every number is counted here from current facts, never by a model."""
    meetings = [(event, day) for event, day, _ in past if day]
    by_month = Counter(day.strftime("%Y-%m") for _, day in meetings)
    months = []
    cursor = today.replace(day=1)
    for _ in range(6):
        months.append({"month": cursor.strftime("%Y-%m"), "count": by_month.get(cursor.strftime("%Y-%m"), 0)})
        cursor = (cursor - dt.timedelta(days=1)).replace(day=1)
    places = Counter(event.place.name for event, _ in meetings if event.place and event.place.status == "confirmed")
    together = Counter(
        (other.id, other.display_name, other.disambiguator)
        for event, _ in meetings
        for other in event.people
        if other.id != person_id
    )
    upcoming = db.scalars(
        select(Event)
        .join(event_people, event_people.c.event_id == Event.id)
        .where(
            Event.user_id == user_id, event_people.c.person_id == person_id, current(Event),
            Event.modality.in_(("planned", "tentative")), Event.event_date >= today,
        )
        .order_by(Event.event_date, Event.id)
    ).all()
    kept = db.scalars(
        select(Commitment)
        .where(Commitment.user_id == user_id, Commitment.counterpart_person_id == person_id, current(Commitment),
               Commitment.state == "done")
        .order_by(Commitment.id.desc())
    ).all()
    next_date = None
    for d in db.scalars(select(ImportantDate).where(ImportantDate.person_id == person_id, current(ImportantDate))):
        if d.month and d.day:
            day = dates.next_occurrence(d.month, d.day, today)
            if next_date is None or day < next_date["date"]:
                next_date = {"date": day, "kind": d.kind, "days_until": (day - today).days, "entry_id": d.entry_id}
    entries = db.scalar(
        select(func.count(func.distinct(Mention.entry_id))).where(Mention.user_id == user_id,
                                                                 Mention.person_id == person_id)
    )
    return {
        "first_seen": min((day for _, day in meetings), default=None),
        "times_met": len(meetings),
        "entries_mentioning": entries or 0,
        "meetings_by_month": list(reversed(months)),
        "places_together": [{"name": n, "count": c} for n, c in places.most_common(5)],
        "seen_with": [
            {"id": pid, "display_name": name, "disambiguator": label, "count": c}
            for (pid, name, label), c in together.most_common(5)
        ],
        "upcoming_plans": upcoming,
        "kept_commitments": kept[:10],
        "next_important_date": next_date,
    }
