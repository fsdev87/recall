"""What has happened with a person, for "last seen", meeting counts, profiles and review cards."""

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entry, Event, event_people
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
