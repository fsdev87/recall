"""Live check of P3 on real Postgres, Gemini and the test calendar.

    python scripts/verify_p3.py

Runs as a throwaway persona, writes one event to GOOGLE_CALENDAR_ID, updates it, removes it again
(each through an approval) and then deletes the persona.
"""

import datetime as dt
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import personas
from scripts.seed import calendar_event_count, ok

NAME = "p3-verification"


def calendar_event(event_id: str) -> dict:
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    from app.config import get_settings

    settings = get_settings()
    credentials = service_account.Credentials.from_service_account_file(
        str(settings.service_account_path), scopes=["https://www.googleapis.com/auth/calendar.events"]
    )
    events = build("calendar", "v3", credentials=credentials, cache_discovery=False).events()
    return events.get(calendarId=settings.google_calendar_id, eventId=event_id).execute()


def steps(api):
    def remember(text: str, recorded_at: str) -> dict:
        entry = ok(api.post("/entries/text", json={"text": text, "recorded_at": recorded_at}))
        return ok(api.post(f"/entries/{entry['id']}/commit", json={}))

    def suggested() -> list[dict]:
        return ok(api.get("/suggestions", params={"status": "suggested"}))

    remember("Project meeting with Ali next Tuesday at 4pm.", "2026-11-20T10:00:00+05:00")
    remember("I'll send Ali the machine learning notes.", "2026-11-20T10:05:00+05:00")
    remember("I need to return Sara's umbrella.", "2026-11-20T10:06:00+05:00")

    offered = [s for s in suggested() if s["source_fact_type"] == "event"]
    yield "a planned event is suggested", len(offered) == 1 and offered[0]["start_date"] == "2026-11-24"
    if not offered:
        return
    before = calendar_event_count()
    first = ok(api.post(f"/suggestions/{offered[0]['id']}/approve"))
    again = ok(api.post(f"/suggestions/{offered[0]['id']}/approve"))
    event = calendar_event(first["calendar_event_id"])
    yield "the approved event is in the test calendar", event["start"]["dateTime"].startswith("2026-11-24T")
    yield "approving twice made one event", (
        again["calendar_event_id"] == first["calendar_event_id"] and calendar_event_count() == before + 1
    )

    answer = ok(api.post("/ask", json={"text": "That meeting with Ali was Wednesday not Tuesday"}))
    proposal = answer["correction"]
    yield "Wednesday not Tuesday is a proposal", bool(proposal) and proposal["new_value"] == "2026-11-25"
    if not proposal:
        print("  got:", answer["answer_type"], answer["answer"])
        return
    ok(api.post(f"/corrections/{proposal['id']}/apply"))
    history = ok(api.get(f"/facts/event/{proposal['fact_id']}/history"))
    yield "a new version supersedes the old", [(v["version"], v["status"]) for v in history] == [
        (1, "superseded"),
        (2, "confirmed"),
    ]
    statuses = {s["id"]: s for s in ok(api.get("/suggestions"))}
    yield "the old suggestion is stale", statuses[offered[0]["id"]]["status"] == "stale"
    updates = [s for s in suggested() if s["action"] == "update"]
    yield "an update is suggested", len(updates) == 1
    ok(api.post(f"/suggestions/{updates[0]['id']}/approve"))
    moved = calendar_event(first["calendar_event_id"])
    yield "the same event moved to Wednesday", (
        moved["start"]["dateTime"].startswith("2026-11-25T") and calendar_event_count() == before + 1
    )

    done = ok(api.post("/ask", json={"text": "I already sent those notes"}))
    target = done["correction"]
    chosen = ok(api.get(f"/facts/commitment/{target['fact_id']}/history"))[-1] if target else {}
    yield "'already sent those notes' finds the notes commitment", (
        bool(target) and target["new_value"] == "done" and "notes" in chosen.get("description", "")
    )

    remember("Ali's birthday is 5 March.", "2026-11-21T10:00:00+05:00")
    remember("Ali's birthday is on 6 March.", "2026-11-21T11:00:00+05:00")
    found = ok(api.get("/conflicts", params={"status": "open"}))
    yield "two birthdays raise a conflict", any(c["fact_type"] == "important_date" for c in found)

    for path in ("/dashboard", "/inbox", "/commitments", "/export", "/people"):
        yield f"GET {path}", api.get(path).status_code == 200
    person = next(p["id"] for p in ok(api.get("/people")) if p["display_name"] == "Ali")
    yield "profile", len(ok(api.get(f"/people/{person}"))["mentions"]) >= 3

    meeting_entry = history[0]["entry_id"]
    ok(api.delete(f"/entries/{meeting_entry}"))
    removals = [s for s in suggested() if s["action"] == "delete"]
    yield "deleting the entry offers to delete its event", len(removals) == 1
    if removals:
        ok(api.post(f"/suggestions/{removals[0]['id']}/approve"))
        yield "the approved delete cleaned the calendar", calendar_event_count() == before


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    failed = 0
    with personas.new_session() as db:
        user_id = personas.create(db, NAME)
        try:
            with personas.client_as(user_id) as api:
                for what, passed in steps(api):
                    failed += not passed
                    print("PASS" if passed else "FAIL", what, flush=True)
        finally:
            db.rollback()
            personas.remove(db, NAME)
            print("test persona deleted")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
