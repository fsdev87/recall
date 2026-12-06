"""The presentation user: a clean memory that shows every feature, for the live demo (docs/DEMO.md).

    python scripts/demo_seed.py            # first time; refuses if the demo user already has data
    python scripts/demo_reset.py           # wipe and reseed, any time (e.g. the morning of the demo)

Only one user is touched: DEMO_ID below, named "[demo] Recall presentation". It is created here, and the
script refuses to delete any user whose id or name differ. The deployed API must serve it, so Render's
DEMO_USER_ID is set to DEMO_ID once (`python scripts/deploy_render.py deploy --demo-user-id <DEMO_ID>`).
With accounts on (A4, D89) the demo user signs in with DEMO_EMAIL and DEMO_PASSWORD from .env; this script
sets them on the user, and uses them to call the API.

What it costs: the 10 text entries are stored from hand-checked extractions (as the evaluation loads gold
memory), so extraction makes no model call; dates are still resolved by code, names by the identity
resolver and conflicts and suggestions by the commit service. Their embeddings are cached in
eval/.cache, so only the first run pays for them (12 requests). The screenshot goes through the
deployed API for real (1 vision and 1 embedding request), because the image must live on Render's disk.
Approving its suggestion writes one event to the test calendar. A reset first deletes the demo user's
events from the test calendar, so they never pile up.
"""

import argparse
import datetime as dt
import sys
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval" / "scripts")]

import httpx
from sqlalchemy import select, update

from app import logs
from app.config import get_settings
from app.models import CalendarSuggestion, Entry, Person, User, UserAnchor
from app.schemas import CommitIn, Extraction
from app.services import audit, auth, changes, ingest, review
from evallib import goldload
from scripts import personas
from scripts.live_auth import demo_login, sign_in

DEMO_ID = uuid.uuid5(personas.NAMESPACE, "recall-presentation")
DEMO_NAME = "[demo] Recall presentation"
API = "https://recall-api-ojmv.onrender.com"
POSTER = ROOT / "eval" / "datasets" / "screenshots" / "images" / "s06.png"  # Hackspace Open Day, 13 Dec 14:00
PKT = ZoneInfo("Asia/Karachi")

PEOPLE = [
    {"key": "hamza_uni", "disambiguator": "uni", "relation": "classmate"},
    {"key": "hamza_cousin", "disambiguator": "cousin", "relation": "cousin"},
    {"key": "ayesha", "disambiguator": None, "relation": "sister"},
    {"key": "bilal", "disambiguator": None, "relation": "friend"},
    {"key": "usman", "disambiguator": None, "relation": "friend"},
    {"key": "sara", "disambiguator": None, "relation": "friend"},
    {"key": "ali", "disambiguator": None, "relation": "friend"},
    {"key": "zainab", "disambiguator": None, "relation": "classmate"},
]


def event(description, kind, people, date, modality, place=None, time=None):
    return {"description": description, "event_type": kind, "people": people, "place": place,
            "date_phrase": date, "time_phrase": time, "modality": modality}


def commitment(description, direction, counterpart, date):
    return {"description": description, "direction": direction, "counterpart": counterpart, "date_phrase": date}


# (days ago, hour in Pakistan, text, [(name as written, person key, relation hint)], facts). Hours of the
# two entries left in review are minutes before now. Every phrase is copied word for word from the text.
COMMITTED = [
    (9, 14, "Had lunch with Hamza from uni at the FAST cafeteria today. He asked for my ML lab notes and I said "
            "I'd send them in two days.",
     [("Hamza", "hamza_uni", "uni")],
     {"events": [event("lunch with Hamza", "meeting", ["Hamza"], "today", "happened", "FAST cafeteria")],
      "commitments": [commitment("send the ML lab notes", "i_owe", "Hamza", "in two days")]}),
    (8, 21, "My cousin Hamza came over from Lahore today and we watched the match together.",
     [("Hamza", "hamza_cousin", "cousin")],
     {"events": [event("watched the match with my cousin Hamza", "meeting", ["Hamza"], "today", "happened")]}),
    (7, 18, "Bilal says Cafe Lantern in F-7 has the best chai in Islamabad. I should try it.",
     [("Bilal", "bilal", None)],
     {"places": [{"name": "Cafe Lantern", "recommended_by": "Bilal"}]}),
    (6, 20, "Ayesha's birthday is on 2 December. She keeps saying she wants a new phone cover.",
     [("Ayesha", "ayesha", None)],
     {"important_dates": [{"person": "Ayesha", "kind": "birthday", "date_phrase": "2 December"}],
      "wishes": [{"person": "Ayesha", "item": "a new phone cover"}]}),
    (5, 13, "Usman borrowed 500 rupees at lunch and said he would return it in ten days.",
     [("Usman", "usman", None)],
     {"commitments": [commitment("return the 500 rupees", "owed_to_me", "Usman", "in ten days")]}),
    (4, 22, "Sara might visit us next weekend, nothing is fixed yet.",
     [("Sara", "sara", None)],
     {"events": [event("Sara's visit", "occasion", ["Sara"], "next weekend", "tentative")]}),
    (3, 19, "I promised Ali I would send him the internship form in a week.",
     [("Ali", "ali", None)],
     {"commitments": [commitment("send the internship form", "i_owe", "Ali", "in a week")]}),
    (2, 20, "Ayesha reminded me that her birthday is on 12 December.",
     [("Ayesha", "ayesha", None)],
     {"important_dates": [{"person": "Ayesha", "kind": "birthday", "date_phrase": "12 December"}]}),
    (1, 17, "Met Hamza from uni at the library today. We planned the project demo for Thursday at 3 pm.",
     [("Hamza", "hamza_uni", "uni")],
     {"events": [event("met Hamza at the library", "meeting", ["Hamza"], "today", "happened", "library"),
                 event("project demo with Hamza", "meeting", ["Hamza"], "Thursday", "planned", time="3 pm")]}),
]
IN_REVIEW = [
    (120, "Had chai with Hamza after class today. I told Ayesha I'd pick up her cake on Saturday.",
     [("Hamza", None), ("Ayesha", None)],
     {"events": [event("chai with Hamza after class", "meeting", ["Hamza"], "today", "happened")],
      "commitments": [commitment("pick up her cake", "i_owe", "Ayesha", "on Saturday")]}),
    (60, "Kal Zainab ke saath dinner hai 8 pm, aur usne kaha woh mujhe notes bhej degi.",
     [("Zainab", None)],
     {"events": [event("dinner with Zainab", "occasion", ["Zainab"], "Kal", "planned", time="8 pm")],
      "commitments": [commitment("send me the notes", "owed_to_me", "Zainab", None)]}),
]


def say(text: str) -> None:
    print(f"{dt.datetime.now():%H:%M:%S} {text}", flush=True)


def extraction(text: str, names: list, facts: dict) -> Extraction:
    span = lambda *needles: goldload._span(text, *needles)  # noqa: E731
    body = {
        "mentions": [{"surface_text": n[0], "relation_hint": n[2] if len(n) > 2 else None, "source_span": n[0]}
                     for n in names],
        "events": [{**e, "source_span": span(e["date_phrase"], *e["people"])} for e in facts.get("events", [])],
        "places": [{**p, "source_span": span(p["name"])} for p in facts.get("places", [])],
        "commitments": [{**c, "source_span": span(c["date_phrase"], c["counterpart"])}
                        for c in facts.get("commitments", [])],
        "wishes": [{**w, "source_span": span(w["person"])} for w in facts.get("wishes", [])],
        "important_dates": [{**d, "source_span": span(d["date_phrase"])} for d in facts.get("important_dates", [])],
        "status_updates": [],
    }
    return Extraction.model_validate(body, context={"raw_text": text})


def store(db, user_id, text: str, recorded: dt.datetime, proposed: Extraction) -> Entry:
    row = Entry(user_id=user_id, kind="text", raw_text=text, recorded_at=recorded.astimezone(dt.timezone.utc),
                status="processing", model="hand-checked", prompt_version="demo_seed")
    db.add(row)
    db.flush()
    ingest.store_candidates(db, row, proposed, text, recorded)
    audit.record(db, user_id, "system", "entry.extracted", "entry", row.id, after=proposed.model_dump(mode="json"))
    row.status = "review"
    db.flush()
    return row


# ---------- Reset: only the demo user, and only its events on the test calendar ----------


def delete_calendar_events(db) -> int:
    from app.services import calendar  # scripts may use it; only the approve endpoint does in the app

    events = db.scalars(
        select(CalendarSuggestion.calendar_event_id).where(
            CalendarSuggestion.user_id == DEMO_ID, CalendarSuggestion.calendar_event_id.is_not(None)
        )
    ).all()
    if not events or not calendar.is_configured():
        return 0
    service, removed = calendar._service(), 0
    for event_id in set(events):
        try:
            service.events().delete(calendarId=get_settings().google_calendar_id, eventId=event_id).execute()
            removed += 1
        except Exception as error:  # already gone (404 or 410) is fine
            if getattr(getattr(error, "resp", None), "status", None) not in (404, 410):
                raise
    return removed


def reset(db) -> None:
    user = db.get(User, DEMO_ID)
    if user is not None:
        if user.name != DEMO_NAME:
            sys.exit("a user with the demo id exists but was not created by this script: not touching it")
        say(f"removed {delete_calendar_events(db)} demo events from the test calendar")
        db.execute(update(Person).where(Person.user_id == DEMO_ID).values(merged_into_id=None))
        db.delete(user)  # cascades to that user's rows only
        db.commit()
    email, password = demo_login()
    db.add(User(id=DEMO_ID, name=DEMO_NAME, email=email,
                password_hash=auth.hash_password(password) if password else None))
    db.flush()
    for anchor in personas.DEFAULT_ANCHORS:
        db.add(UserAnchor(user_id=DEMO_ID, **anchor))
    db.commit()


# ---------- Seeding ----------


def seed_text(db, now: dt.datetime) -> None:
    persona = goldload.Persona("demo", DEMO_ID, {"people": PEOPLE})
    for days, hour, text, names, facts in COMMITTED:
        recorded = (now - dt.timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
        row = store(db, DEMO_ID, text, recorded, extraction(text, names, facts))
        resolved = review.resolve_mentions(db, row)
        gold = [{"surface_text": n[0], "person_key": n[1]} for n in names]
        decisions, key_of = goldload.simulated_user(persona, resolved, gold)
        done = review.commit_entry(db, DEMO_ID, row.id, CommitIn.model_validate({"mention_decisions": decisions}))
        changes.after_commit(db, done)
        for item in resolved:
            if (key := key_of.get(item.mention.id)) and item.mention.person_id:
                persona.people.setdefault(key, item.mention.person_id)
        db.commit()
        ingest.embed_entry(db, row, text, row.id)
        db.commit()
        say(f"committed: {text[:60]}")
    for minutes, text, names, facts in IN_REVIEW:
        row = store(db, DEMO_ID, text, now - dt.timedelta(minutes=minutes), extraction(text, names, facts))
        db.commit()
        ingest.embed_entry(db, row, text, row.id)
        db.commit()
        say(f"waiting for review: {text[:60]}")


def api_serves_demo_user(client: httpx.Client) -> bool:
    people = client.get("/people").json()
    return {p.get("disambiguator") for p in people if p["display_name"] == "Hamza"} == {"uni", "cousin"}


def seed_screenshot(client: httpx.Client) -> None:
    uploaded = (dt.datetime.now(PKT) - dt.timedelta(hours=26)).isoformat()
    with POSTER.open("rb") as image:
        entry = client.post("/entries/screenshot", files={"image": ("poster.png", image, "image/png")},
                            data={"recorded_at": uploaded}).raise_for_status().json()
    if entry["status"] != "review":
        sys.exit(f"the screenshot came back {entry['status']}: is the app key's daily quota used up?")
    client.post(f"/entries/{entry['id']}/commit", json={}).raise_for_status()
    waiting = [s for s in client.get("/suggestions").json() if s["entry_id"] == entry["id"] and s["status"] == "suggested"]
    if not waiting:
        sys.exit("the poster made no calendar suggestion")
    approved = client.post(f"/suggestions/{waiting[0]['id']}/approve").raise_for_status().json()
    say(f"screenshot committed, its event approved: {approved['title']} ({approved['status']})")


def check(client: httpx.Client) -> list[str]:
    """Every feature the demo needs, read back through the deployed API. No model calls."""
    dash = client.get("/dashboard").json()
    people = client.get("/people").json()
    inbox = client.get("/inbox").json()
    conflicts = client.get("/conflicts", params={"status": "open"}).json()
    suggestions = client.get("/suggestions").json()
    hamza = next(p for p in people if p.get("disambiguator") == "uni")
    profile = client.get(f"/people/{hamza['id']}").json()
    ayesha = client.get(f"/people/{next(p['id'] for p in people if p['display_name'] == 'Ayesha')}").json()
    bilal = client.get(f"/people/{next(p['id'] for p in people if p['display_name'] == 'Bilal')}").json()
    titles = [s["title"] for s in suggestions]
    checks = {
        "two different Hamzas": sum(p["display_name"] == "Hamza" for p in people) == 2,
        "an overdue commitment I owe": any("ML lab notes" in c["description"] for c in dash["overdue"]),
        "an open commitment I owe, not yet due": any("internship form" in c["description"] for c in dash["i_owe"]),
        "a commitment owed to me": any("500 rupees" in c["description"] for c in dash["owed_to_me"]),
        "Hamza (uni) met twice, with a planned demo": len(profile["meetings_last_30_days"]) >= 2,
        "a birthday and a wish for Ayesha": bool(ayesha["important_dates"]) and bool(ayesha["wishes"]),
        "a cafe recommended by Bilal": any(p["name"] == "Cafe Lantern" for p in bilal["recommended_places"]),
        "an open birthday conflict": any(c["fact_type"] == "important_date" for c in conflicts),
        "the tentative visit made no suggestion": not any("Sara" in t for t in titles),
        "one approved event in the test calendar": sum(s["status"] == "created" for s in suggestions) == 1,
        "suggestions waiting for approval": sum(s["status"] == "suggested" for s in suggestions) >= 2,
        "two entries waiting for review": len(inbox["entries"]) == 2,
    }
    return [f"{'ok  ' if passed else 'FAIL'} {name}" for name, passed in checks.items()]


def main(force_reset: bool = False) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="wipe the demo user first (what demo_reset.py does)")
    parser.add_argument("--api", default=API)
    args = parser.parse_args()
    logs.configure()
    settings = get_settings()
    settings.llm_cache_dir = ROOT / "eval" / ".cache"  # embeddings of these fixed texts are paid for once
    db = personas.new_session()
    try:
        existing = db.get(User, DEMO_ID)
        if existing and db.scalar(select(Entry.id).where(Entry.user_id == DEMO_ID).limit(1)) and not (args.reset or force_reset):
            sys.exit("the demo user already has data: run scripts/demo_reset.py to wipe and reseed it")
        reset(db)
        say(f"demo user {DEMO_ID} is empty")
        seed_text(db, dt.datetime.now(PKT))
    finally:
        db.close()

    with httpx.Client(base_url=args.api, timeout=180) as client:
        for attempt in range(6):  # a sleeping free instance takes about a minute
            try:
                client.get("/health").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(20)
        if problem := sign_in(client):
            say(problem)
            return 1
        if not api_serves_demo_user(client):
            say(f"the deployed API does not serve the demo user yet. Run once, then this script again:\n"
                f"    python scripts/deploy_render.py deploy --demo-user-id {DEMO_ID}")
            return 1
        seed_screenshot(client)
        results = check(client)
    for line in results:
        print(f"  {line}")
    failed = [line for line in results if line.startswith("FAIL")]
    say("demo data ready" if not failed else f"{len(failed)} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
