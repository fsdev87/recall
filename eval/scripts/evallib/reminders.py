"""Commitments and reminders, end to end: text -> extraction -> review -> commit -> suggestions (SPEC 11).

The simulated user answers the name cards from gold and otherwise presses "confirm all", so extraction
and date mistakes reach the suggestions as they would in real use. The calendar is an in-memory fake
here (the real one is exercised by backend/scripts/verify_p3.py). It still has Google's rule of unique ids.
"""

import datetime as dt
import hashlib
from collections import Counter
from types import SimpleNamespace

from evallib import common, extraction, goldload

from googleapiclient.errors import HttpError
from sqlalchemy import select

from app.models import CalendarSuggestion, Commitment, Entry, Event, ImportantDate, Wish
from app.schemas import CommitIn
from app.services import calendar, changes, extract, facts, ingest, review
from scripts import personas as test_users


class FakeCalendar:
    def __init__(self):
        self.events: dict[str, dict] = {}
        self.writes = 0

    def events_api(self):
        fake = self

        def run(event_id, body, must_exist):
            def execute():
                fake.writes += 1
                if must_exist != (event_id in fake.events):
                    raise HttpError(SimpleNamespace(status=404 if must_exist else 409, reason="no"), b"{}")
                if body is None:
                    del fake.events[event_id]
                else:
                    fake.events[event_id] = body

            return SimpleNamespace(execute=execute)

        return SimpleNamespace(
            insert=lambda calendarId, body: run(body["id"], body, False),
            update=lambda calendarId, eventId, body: run(eventId, body, True),
            delete=lambda calendarId, eventId: run(eventId, None, True),
        )


def gold_suggestions(entries: list[dict]) -> list[dict]:
    """SPEC 6.9, with two entries stating one yearly date counted once."""
    wanted, seen = [], set()
    for entry in entries:
        for event in entry["gold"]["events"]:
            if event["modality"] == "planned" and event["date"]:
                wanted.append({"id": event["id"], "entry": entry["id"], "type": "event", "day": event["date"],
                               "what": event["description"]})
        for c in entry["gold"]["commitments"]:
            if c["due_date"]:
                wanted.append({"id": c["id"], "entry": entry["id"], "type": "commitment", "day": c["due_date"],
                               "what": c["description"]})
        for d in entry["gold"]["important_dates"]:
            key = (entry["persona"], d["person"], d["kind"], d["month"], d["day"])
            if key not in seen:
                seen.add(key)
                wanted.append({"id": d["id"], "entry": entry["id"], "type": "important_date",
                               "day": f"{d['month']:02}-{d['day']:02}", "what": f"{d['person_surface']} {d['kind']}"})
    return wanted


def capture(db, user_id, entry: dict) -> int:
    recorded = dt.datetime.fromisoformat(entry["recorded_at"]).astimezone(dt.timezone.utc)
    row = Entry(user_id=user_id, kind="text", raw_text=entry["text"], recorded_at=recorded, status="processing")
    db.add(row)
    db.commit()
    entry_id = row.id
    ingest.process_entry(db, row)  # the extraction comes from the cache, as it was evaluated
    db.expire_all()
    if db.get(Entry, entry_id).status != "review":
        raise RuntimeError("capture failed")
    return entry_id


def commit(db, persona: goldload.Persona, entry: dict, entry_id: int) -> None:
    row = db.get(Entry, entry_id)
    resolved = review.resolve_mentions(db, row)
    decisions, key_of = goldload.simulated_user(persona, resolved, entry["gold"]["mentions"])
    named = {(link.type, link.id) for item in resolved for link in item.candidates.facts if key_of.get(item.mention.id)}
    rejected = []
    for fact in facts.of_entry(db, entry_id, "pending"):
        incomplete = isinstance(fact, (Wish, ImportantDate)) and facts.key(fact) not in named
        if isinstance(fact, ImportantDate) and not (fact.month and fact.day):
            incomplete = True
        if incomplete:
            rejected.append(facts.key_out(fact))  # what the review screen would force
    body = CommitIn.model_validate({"rejected": rejected, "mention_decisions": decisions})
    changes.after_commit(db, review.commit_entry(db, persona.user_id, entry_id, body))
    for item in resolved:
        if (key := key_of.get(item.mention.id)) and item.mention.person_id:
            persona.people.setdefault(key, item.mention.person_id)
    db.commit()
    db.expire_all()


def approve_twice(db, personas: list, fake: FakeCalendar) -> dict:
    """Approve everything twice: there must still be one event per fact."""
    original = calendar._service, calendar.is_configured
    calendar._service = lambda: SimpleNamespace(events=fake.events_api)
    calendar.is_configured = lambda: True
    approved = 0
    failed = 0
    try:
        for persona in personas:
            rows = db.scalars(
                select(CalendarSuggestion).where(
                    CalendarSuggestion.user_id == persona.user_id, CalendarSuggestion.status == "suggested"
                )
            ).all()
            with test_users.client_as(persona.user_id) as api:
                for suggestion_id in [row.id for row in rows]:
                    codes = [api.post(f"/suggestions/{suggestion_id}/approve").status_code for _ in range(2)]
                    failed += codes != [200, 200]
                    approved += 1
            db.expire_all()
    finally:
        calendar._service, calendar.is_configured = original
    shown = Counter(
        hashlib.sha256(repr((e.get("summary"), e.get("description"), e["start"])).encode()).hexdigest()
        for e in fake.events.values()
    )
    return {
        "approved": approved,
        "approvals_failed": failed,
        "calendar_events": len(fake.events),
        "duplicate_events": max(0, len(fake.events) - approved) + sum(n - 1 for n in shown.values()),
    }


def ready(entries: list[dict]) -> list[dict]:
    """The leading entries whose extraction is cached or affordable. The app would record an exhausted
    quota as a failed capture, which must not be scored as the system's mistake."""
    for number, entry in enumerate(entries):
        try:
            common.attempt(lambda: extract.extract(entry["text"]))
        except common.QuotaExhausted:
            return entries[:number]
    return entries


def run(db) -> dict:
    every, specs = common.load("extraction"), common.personas()
    entries = ready(every)
    if not entries:
        return {"status": "blocked", "reason": "the daily quota ran out before any entry", "failures": []}
    specs = {key: spec for key, spec in specs.items() if any(e["persona"] == key for e in entries)}
    fake = FakeCalendar()
    original_service = calendar._service
    calendar._service = lambda: SimpleNamespace(events=fake.events_api)  # any write before approval lands here
    personas, spent, failures = {}, [], []
    entry_ids: dict[str, int] = {}
    try:
        for key, spec in specs.items():
            anchors = [{**a, "date": dt.date.fromisoformat(a["date"]) if a["date"] else None} for a in spec["anchors"]]
            user_id = test_users.create(db, goldload.user_name(key, "e2e"), anchors)
            persona = personas[key] = goldload.Persona(key, user_id, spec)
            for entry in [e for e in entries if e["persona"] == key]:
                entry_id, used = common.attempt(lambda: capture(db, user_id, entry))
                if not used["error"]:
                    entry_ids[entry["id"]] = entry_id
                    try:
                        commit(db, persona, entry, entry_id)
                    except Exception as problem:
                        db.rollback()
                        used["error"] = f"commit_{type(problem).__name__}"
                        failures.append(common.failure(entry["id"], "end_to_end", "commit_refused", got=str(getattr(problem, "message", ""))))
                else:
                    db.rollback()
                    failures.append(common.failure(entry["id"], "end_to_end", "capture_failed", got=used["error"]))
                spent.append(used)
            common.say(f"reminders {key}: committed")
    finally:
        calendar._service = original_service
    unapproved = fake.writes

    metrics, wrong = score(db, entries, personas, entry_ids)
    users = [persona.user_id for persona in personas.values()]
    created_early = db.scalars(
        select(CalendarSuggestion.id).where(
            CalendarSuggestion.user_id.in_(users),
            (CalendarSuggestion.calendar_event_id.is_not(None)) | (CalendarSuggestion.status == "created"),
        )
    ).all()
    metrics["events_created_without_approval"] = unapproved + len(created_early)
    metrics |= approve_twice(db, list(personas.values()), fake)
    result = {
        "status": "ok",
        "n": len(entries),
        "systems": {"end_to_end": {**metrics, "performance": common.performance(spent)}},
        "failures": failures + wrong,
    }
    if len(entries) < len(every):
        result |= {
            "status": "incomplete",
            "reason": f"the daily quota ran out. Scored on the first {len(entries)} of {len(every)} entries.",
        }
    return result


def score(db, entries: list[dict], personas: dict, entry_ids: dict[str, int]) -> tuple[dict, list[dict]]:
    dataset_id = {value: key for key, value in entry_ids.items()}
    users = [persona.user_id for persona in personas.values()]
    failures = []

    offered = []
    rows = db.scalars(
        select(CalendarSuggestion).where(CalendarSuggestion.user_id.in_(users), CalendarSuggestion.action == "create")
    ).all()
    for row in rows:
        day = row.start_date.strftime("%m-%d") if row.source_fact_type == "important_date" else row.start_date.isoformat()
        offered.append({"entry": dataset_id.get(row.entry_id), "type": row.source_fact_type, "day": day, "what": row.title})

    wanted = gold_suggestions(entries)
    unmatched, missed = list(offered), []
    for gold in wanted:
        options = [o for o in unmatched if all(o[k] == gold[k] for k in ("entry", "type", "day"))]
        if options:
            unmatched.remove(max(options, key=lambda o: extraction.similar(o["what"], gold["what"])))
        else:
            missed.append(gold)
            failures.append(common.failure(gold["id"], "end_to_end", f"missed_suggestion_{gold['type']}", f"{gold['what']} on {gold['day']}"))

    by_id = {entry["id"]: entry for entry in entries}
    tentative_suggested = 0
    for extra in unmatched:
        events = by_id[extra["entry"]]["gold"]["events"] if extra["entry"] else []
        unsure = [e for e in events if e["modality"] in ("tentative", "cancelled")]
        is_unsure = extra["type"] == "event" and any(
            e["date"] == extra["day"] or len(events) == 1 for e in unsure
        )
        tentative_suggested += is_unsure
        kind = "tentative_suggested" if is_unsure else f"incorrect_suggestion_{extra['type']}"
        failures.append(common.failure(extra["entry"] or "?", "end_to_end", kind, "", f"{extra['what']} on {extra['day']}"))

    found = db.scalars(
        select(Commitment).where(
            Commitment.user_id.in_(users), Commitment.version == 1, Commitment.status.in_(("confirmed", "superseded"))
        )
    ).all()
    gold_commitments = [(e["id"], c) for e in entries for c in e["gold"]["commitments"]]
    missed_commitments = 0
    for entry_id, gold in gold_commitments:
        here = [c for c in found if dataset_id.get(c.entry_id) == entry_id]
        options = [
            c for c in here
            if extraction.similar(c.description, gold["description"]) >= 0.4
            or extraction.similar(c.source_span, gold["description"]) >= 0.4
            or (c.date_phrase and extraction.same_phrase(c.date_phrase, gold["date_phrase"]))
        ]
        if options:
            found.remove(options[0])
        else:
            missed_commitments += 1
            failures.append(common.failure(gold["id"], "end_to_end", "missed_commitment", gold["description"]))

    correct = len(wanted) - len(missed)
    metrics = {
        "commitments": len(gold_commitments),
        "missed_commitments": missed_commitments,
        "missed_commitment_rate": common.ratio(missed_commitments, len(gold_commitments)),
        "suggestions": common.prf(correct, len(unmatched), len(missed)),
        "incorrect_suggestions": len(unmatched),
        "missed_suggestions": len(missed),
        "tentative_wrongly_suggested": tentative_suggested,
        "proposed_status_updates": _status_updates(db, entries, users, entry_ids, failures),
    }
    return metrics, failures


def _status_updates(db, entries: list, users: list, entry_ids: dict, failures: list) -> dict:
    """SPEC 6.5: was the right commitment proposed as done?"""
    from app.models import PendingCorrection
    from app.services import corrections

    rows = db.scalars(select(PendingCorrection).where(PendingCorrection.user_id.in_(users))).all()
    source = {row.id: corrections.source_entry(db, row) for row in rows}
    texts = {c["id"]: c for e in entries for c in e["gold"]["commitments"]}
    hits = []
    for entry in entries:
        for update in entry["gold"]["status_updates"]:
            target = texts.get(update["target"])
            right = False
            for row in rows:
                if entry["id"] in entry_ids and source[row.id] == entry_ids[entry["id"]] and target:
                    fact = db.get(Commitment if row.fact_type == "commitment" else Event, row.fact_id)
                    same_entry = fact and fact.entry_id == entry_ids.get(update["target"].split(".")[0])
                    right |= bool(same_entry) and row.new_value == update["new_state"]
            hits.append(right)
            if not right:
                failures.append(common.failure(entry["id"], "end_to_end", "status_update_not_proposed", update["target"]))
    return common.rate(hits)
