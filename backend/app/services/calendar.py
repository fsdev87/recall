"""Google Calendar through a service account. Without configuration every function is a no-op."""

import datetime as dt
import hashlib
import logging

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import get_settings
from app.models import Birthday, Promise
from app.services import dates
from app.services.calls import record_call

log = logging.getLogger("recall.calendar")
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


def is_configured() -> bool:
    settings = get_settings()
    path = settings.service_account_path
    return bool(settings.google_calendar_id and path and path.is_file())


def _service():
    # Built per call: the underlying httplib2 transport is not thread-safe.
    credentials = service_account.Credentials.from_service_account_file(
        str(get_settings().service_account_path), scopes=SCOPES
    )
    return build("calendar", "v3", credentials=credentials, cache_discovery=False)


def build_event(fact: Birthday | Promise, on: dt.date) -> dict | None:
    """The event body, or None when the fact has no date to put on a calendar."""
    if isinstance(fact, Birthday):
        start = dates.next_birthday(fact.month, fact.day, on)
        summary = f"{fact.person.canonical_name}'s birthday"
        # BYMONTHDAY=29 would fire only in leap years; -1 is the last day of February.
        day = -1 if (fact.month, fact.day) == (2, 29) else fact.day
        recurrence = [f"RRULE:FREQ=YEARLY;BYMONTH={fact.month};BYMONTHDAY={day}"]
    elif fact.due_date:
        start = fact.due_date
        summary = f"Promise: {fact.description}"
        if fact.to_person:
            summary += f" ({fact.to_person.canonical_name})"
        recurrence = []
    else:
        return None
    event = {
        "summary": summary,
        "description": f'From Recall entry {fact.entry_id}: "{fact.source_span}"',
        "start": {"date": start.isoformat()},
        "end": {"date": (start + dt.timedelta(days=1)).isoformat()},  # exclusive
        "transparency": "transparent",
    }
    if recurrence:
        event["recurrence"] = recurrence
    return event


def create_event(fact: Birthday | Promise, entry_id: int) -> str | None:
    """Create the event, or update it if the fact already has one. Returns the event id."""
    if not is_configured():
        return None
    body = build_event(fact, dates.today())
    if body is None:
        return None
    calendar_id = get_settings().google_calendar_id
    # An id derived from the row makes a retry collide (409) instead of creating a duplicate.
    key = f"{fact.__tablename__}:{fact.user_id}:{fact.id}:{fact.created_at}"
    event_id = fact.calendar_event_id or hashlib.sha256(key.encode()).hexdigest()[:40]

    with record_call("calendar.create_event", entry_id=entry_id):
        events = _service().events()
        if fact.calendar_event_id:
            events.update(calendarId=calendar_id, eventId=event_id, body=body).execute()
        else:
            try:
                events.insert(calendarId=calendar_id, body={**body, "id": event_id}).execute()
            except HttpError as error:
                if error.resp.status != 409:
                    raise
    return event_id


def delete_event(event_id: str) -> None:
    if not is_configured():
        return
    with record_call("calendar.delete_event"):
        try:
            _service().events().delete(calendarId=get_settings().google_calendar_id, eventId=event_id).execute()
        except HttpError as error:
            if error.resp.status not in (404, 410):  # already gone
                raise
