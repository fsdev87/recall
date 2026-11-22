"""Google Calendar through a service account.

R3: the ONLY permitted caller is the suggestion approve endpoint (routers/suggestions.py), which is
not built yet. Do not import this module anywhere else; tests/test_rules.py enforces it.
"""

import datetime as dt
import hashlib

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import get_settings
from app.models import CalendarSuggestion
from app.services.calls import record_call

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


def build_event(suggestion: CalendarSuggestion) -> dict:
    day, at = suggestion.start_date, suggestion.start_time
    if suggestion.all_day or at is None:
        start = {"date": day.isoformat()}
        end = {"date": (day + dt.timedelta(days=1)).isoformat()}  # exclusive
    else:
        begins = dt.datetime.combine(day, at)
        zone = get_settings().app_timezone
        start = {"dateTime": begins.isoformat(), "timeZone": zone}
        end = {"dateTime": (begins + dt.timedelta(hours=1)).isoformat(), "timeZone": zone}
    event = {"summary": suggestion.title, "start": start, "end": end}
    if suggestion.entry_id:
        event["description"] = f"From Recall entry {suggestion.entry_id}"
    if suggestion.recurrence:
        event["recurrence"] = [suggestion.recurrence]
    return event


def apply_suggestion(suggestion: CalendarSuggestion) -> str:
    """Carry out one approved suggestion and return the calendar event id."""
    if suggestion.status != "approved":
        raise PermissionError("only an approved suggestion may write to the calendar (R3)")
    if not is_configured():
        raise RuntimeError("Google Calendar is not configured")
    event_id = suggestion.calendar_event_id
    if suggestion.action == "create" and event_id:
        return event_id  # already created
    if suggestion.action != "create" and not event_id:
        raise ValueError(f"cannot {suggestion.action} without a calendar_event_id")

    calendar_id = get_settings().google_calendar_id
    with record_call(f"calendar.{suggestion.action}", entry_id=suggestion.entry_id):
        events = _service().events()
        try:
            if suggestion.action == "create":
                # An id derived from the row makes a retry collide (409) instead of duplicating.
                key = f"{suggestion.user_id}:{suggestion.id}:{suggestion.created_at}"
                event_id = hashlib.sha256(key.encode()).hexdigest()[:40]
                events.insert(calendarId=calendar_id, body={**build_event(suggestion), "id": event_id}).execute()
            elif suggestion.action == "update":
                events.update(calendarId=calendar_id, eventId=event_id, body=build_event(suggestion)).execute()
            else:
                events.delete(calendarId=calendar_id, eventId=event_id).execute()
        except HttpError as error:
            already_done = {"create": (409,), "update": (), "delete": (404, 410)}[suggestion.action]
            if error.resp.status not in already_done:
                raise
    return event_id
