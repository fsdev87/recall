import datetime as dt
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from app.models import (
    AuditLog,
    CalendarSuggestion,
    Commitment,
    Conflict,
    Event,
    Mention,
    PendingCorrection,
    Person,
    UserAnchor,
)
from app.schemas import EntryOut, Extraction
from app.services import calendar, deletion, extract, ingest, search

EMPTY = {key: [] for key in Extraction.model_fields}
TEXT = "I met Ali on Monday at 5pm. I'll call Sara by Friday. Sara's birthday is 5 March."
RECORDED = dt.datetime(2026, 11, 18, 10)


def proposal(text=TEXT, **overrides) -> Extraction:
    return Extraction.model_validate({**EMPTY, **overrides}, context={"raw_text": text})


def event(span, people=(), modality="happened", **extra) -> dict:
    return {
        "source_span": span,
        "description": "event",
        "event_type": "meeting",
        "people": list(people),
        "modality": modality,
        **extra,
    }


def test_extraction_has_the_spec_sections():
    assert list(Extraction.model_fields) == [
        "mentions", "events", "places", "commitments", "wishes", "important_dates", "status_updates",
    ]


@pytest.mark.parametrize(
    "item",
    [
        event("I met Bilal"),
        event("i met ali"),
        event("I met Ali", date_phrase="2026-11-16"),
        event("I met Ali", time_phrase="17:00"),
        event("I met Ali", people=["Hamza"]),
        event("I met Ali", modality="confirmed"),
    ],
)
def test_ungrounded_or_invalid_extraction_is_rejected(item):
    with pytest.raises(ValidationError):
        proposal(events=[item])


@pytest.fixture
def scripted(monkeypatch):
    @contextmanager
    def no_log(*args, **kwargs):
        yield SimpleNamespace(ok=True)

    monkeypatch.setattr(extract, "record_call", no_log)
    prompts = []

    def script(*outputs):
        remaining = iter(outputs)

        def generate(stats, prompt, config):
            prompts.append(prompt)
            return SimpleNamespace(text=next(remaining))

        monkeypatch.setattr(extract.llm, "generate", generate)
        monkeypatch.setattr(ingest, "embed_entry", lambda *args: None)
        return prompts

    return script


def test_extraction_retries_once_with_the_error(scripted):
    prompts = scripted("not json", json.dumps(EMPTY))
    assert extract.extract(TEXT) is not None
    assert "failed validation" in prompts[1]


def test_invalid_twice_fails_the_entry_and_keeps_the_raw_output(db, make_entry, scripted):
    prompts = scripted("not json", "still not json")
    entry = make_entry(TEXT, status="processing")
    ingest.process_entry(db, entry)
    assert entry.status == "failed"
    assert len(prompts) == 2
    assert db.scalar(select(AuditLog)).after == {"raw_outputs": ["not json", "still not json"]}


def test_capture_ends_in_review_with_nothing_confirmed(db, make_entry, scripted):
    update = {"source_span": "I met Ali", "description": "done", "refers_to": "event"}
    scripted(json.dumps({**EMPTY, "events": [event("I met Ali", ["Ali"])], "status_updates": [update]}))
    entry = make_entry(TEXT, status="processing")
    ingest.process_entry(db, entry)

    assert entry.status == "review"
    assert set(db.scalars(select(Event.status))) == {"pending"}
    assert db.scalar(select(func.count(Person.id))) == 0
    assert db.scalar(select(func.count(CalendarSuggestion.id))) == 0  # only commit suggests
    assert db.scalar(select(AuditLog)).after["status_updates"] == [update]


def test_store_candidates_resolves_dates_in_code(db, make_entry):
    entry = make_entry(TEXT)
    proposed = proposal(
        events=[event("I met Ali on Monday at 5pm", ["Ali"], date_phrase="Monday", time_phrase="5pm")],
        commitments=[
            {
                "source_span": "I'll call Sara by Friday",
                "description": "call",
                "direction": "i_owe",
                "counterpart": "Sara",
                "date_phrase": "by Friday",
            }
        ],
        important_dates=[
            {"source_span": "Sara's birthday is 5 March", "person": "Sara", "kind": "birthday", "date_phrase": "5 March"}
        ],
    )
    ingest.store_candidates(db, entry, proposed, TEXT, RECORDED)
    db.commit()
    db.refresh(entry)

    met, owed, birthday = entry.events[0], entry.commitments[0], entry.important_dates[0]
    assert (met.event_date, met.event_time, met.date_resolved) == (dt.date(2026, 11, 16), dt.time(17), True)
    assert (owed.due_date, owed.state, owed.change_reason) == (dt.date(2026, 11, 20), "open", "extraction")
    assert (birthday.month, birthday.day, birthday.person_id) == (3, 5, None)

    mentions = {m.surface_text: m for m in entry.mentions}
    assert {m.resolution for m in mentions.values()} == {"new_person"}
    assert {link["type"] for link in mentions["Sara"].candidates["facts"]} == {"commitment", "important_date"}
    assert EntryOut.model_validate(entry).mentions  # the stored JSON fits the API schema


def test_unambiguous_known_name_is_linked(db, make_entry, make_person):
    ali, entry = make_person("Ali"), make_entry(TEXT)
    ingest.store_candidates(db, entry, proposal(events=[event("I met Ali", ["Ali"])]), TEXT, RECORDED)
    assert [p.id for p in db.scalar(select(Event)).people] == [ali.id]


def test_ambiguous_name_is_left_for_the_user(db, make_entry, make_person):
    make_person("Ali", "uni")
    make_person("Ali", "cousin")
    entry = make_entry(TEXT)
    ingest.store_candidates(db, entry, proposal(events=[event("I met Ali", ["Ali"])]), TEXT, RECORDED)
    assert db.scalar(select(Event)).people == []
    mention = db.scalar(select(Mention))
    assert mention.resolution == "unresolved" and len(mention.candidates["people"]) == 2


def test_two_people_with_one_name_in_one_entry_stay_unresolved(db, make_entry, make_person):
    make_person("Hamza")
    text = "I met Hamza from uni and my cousin Hamza."
    mentions = [
        {"source_span": "Hamza from uni", "surface_text": "Hamza", "relation_hint": "uni friend"},
        {"source_span": "my cousin Hamza", "surface_text": "Hamza", "relation_hint": "cousin"},
    ]
    proposed = proposal(text, mentions=mentions, events=[event("I met Hamza", ["Hamza"])])
    ingest.store_candidates(db, make_entry(text), proposed, text, RECORDED)
    assert list(db.scalars(select(Mention.resolution))) == ["unresolved", "unresolved"]
    assert db.scalar(select(Event)).people == []


@pytest.mark.parametrize("span", ["I might meet Ali", "maybe meet Ali", "I will probably meet Ali"])
def test_hedged_plans_are_tentative(db, make_entry, span):
    ingest.store_candidates(db, make_entry(span), proposal(span, events=[event(span, modality="planned")]), span, RECORDED)
    assert db.scalar(select(Event.modality)) == "tentative"


def test_anchor_dates_come_from_user_anchors(db, user_id, make_entry):
    db.add(UserAnchor(user_id=user_id, name="Eid", aliases=[], date=dt.date(2026, 11, 25)))
    db.commit()
    text = "I'll meet Ali after Eid"
    proposed = proposal(text, events=[event(text, modality="planned", date_phrase="after Eid")])
    ingest.store_candidates(db, make_entry(text), proposed, text, RECORDED)
    assert db.scalar(select(Event.event_date)) == dt.date(2026, 11, 26)


# ---------- Deletion (R9) ----------


def test_delete_entry_is_real_and_only_offers_calendar_deletes(db, user_id, make_entry, make_person):
    entry, other = make_entry("private"), make_entry("kept")
    ali = make_person("Ali")
    common = {"user_id": user_id, "source_span": "x", "description": "x", "direction": "i_owe"}
    mine = Commitment(entry_id=entry.id, **common)
    kept = Commitment(entry_id=other.id, completed_by_entry_id=entry.id, **common)
    db.add_all([mine, kept])
    db.flush()
    fact = {"user_id": user_id, "source_fact_type": "commitment", "source_fact_id": mine.id, "entry_id": entry.id}
    when = {"title": "call", "start_date": dt.date(2026, 11, 20), "action": "create"}
    db.add_all(
        [
            CalendarSuggestion(**fact, **when, status="created", calendar_event_id="event1"),
            CalendarSuggestion(**fact, **when, status="suggested"),
            Conflict(user_id=user_id, fact_type="commitment", fact_a_id=kept.id, fact_b_id=mine.id, field="state"),
            PendingCorrection(user_id=user_id, input_text="x", fact_type="commitment", fact_id=mine.id, field="state"),
            AuditLog(user_id=user_id, actor="system", action="x", target_type="entry", target_id=entry.id, after={"a": 1}),
            Mention(user_id=user_id, entry_id=entry.id, surface_text="Ali", source_span="x", person_id=ali.id,
                    resolution="auto", candidates={}),
        ]
    )
    db.commit()

    deletion.delete_entry(db, entry)
    db.commit()

    assert list(db.scalars(select(Commitment.id))) == [kept.id]
    assert db.scalar(select(Commitment.completed_by_entry_id)) is None
    for model in (Conflict, PendingCorrection, Mention, Person):
        assert db.scalar(select(func.count(model.id))) == 0
    offer = db.scalars(select(CalendarSuggestion)).one()
    assert (offer.action, offer.status, offer.calendar_event_id) == ("delete", "suggested", "event1")
    assert offer.entry_id is None
    audit = db.scalars(select(AuditLog)).one()
    assert (audit.action, audit.before, audit.after) == ("entry.deleted", None, None)


# ---------- Calendar ----------


def suggestion(**fields) -> CalendarSuggestion:
    base = {"title": "Sara's birthday", "start_date": dt.date(2026, 11, 30), "all_day": True, "action": "create"}
    return CalendarSuggestion(**{**base, **fields})


def test_all_day_event():
    body = calendar.build_event(suggestion())
    assert (body["start"]["date"], body["end"]["date"]) == ("2026-11-30", "2026-12-01")
    assert "recurrence" not in body


def test_timed_recurring_event():
    rule = "RRULE:FREQ=YEARLY;BYMONTH=11;BYMONTHDAY=30"
    body = calendar.build_event(suggestion(all_day=False, start_time=dt.time(23, 30), recurrence=rule))
    assert body["start"] == {"dateTime": "2026-11-30T23:30:00", "timeZone": "Asia/Karachi"}
    assert body["end"]["dateTime"] == "2026-12-01T00:30:00"
    assert body["recurrence"] == [rule]


@pytest.mark.parametrize("status", ["suggested", "dismissed", "stale", "failed"])
def test_calendar_refuses_anything_not_approved(status):
    with pytest.raises(PermissionError):
        calendar.apply_suggestion(suggestion(status=status))


def test_calendar_does_not_create_twice(monkeypatch):
    monkeypatch.setattr(calendar, "is_configured", lambda: True)
    monkeypatch.setattr(calendar, "_service", lambda: pytest.fail("must not call the API"))
    assert calendar.apply_suggestion(suggestion(status="approved", calendar_event_id="event1")) == "event1"


# ---------- Search ----------


@pytest.fixture
def search_sql(monkeypatch):
    monkeypatch.setattr(search, "get_embedder", lambda: SimpleNamespace(embed_query=lambda q: [0.0] * 768))

    def run(**filters) -> list[str]:
        queries = []
        db = SimpleNamespace(scalars=lambda query: queries.append(query) or [])
        search.hybrid_search(db, "user", "university", **filters)
        return [str(query.compile(dialect=postgresql.dialect())) for query in queries[:2]]

    return run


def test_full_text_query_does_not_stem_twice(search_sql):
    sql = next(q for q in search_sql() if "tsv" in q)  # the full-text query, whichever runs first
    assert " to_tsquery(" not in sql
    assert "AS TSQUERY)" in sql


def test_both_searches_only_read_committed_entries_and_apply_filters(search_sql):
    for sql in search_sql(start=dt.date(2026, 10, 1), end=dt.date(2026, 10, 31), person_id=1):
        assert "entries.status = " in sql
        assert "entries.recorded_at >= " in sql and "entries.recorded_at < " in sql
        assert "mentions.person_id = " in sql


def test_reciprocal_rank_fusion_rewards_agreement():
    assert search.reciprocal_rank_fusion([[1, 2, 3], [2, 4]])[0] == 2
    assert search.reciprocal_rank_fusion([[], []]) == []


def test_a_failed_entry_can_be_retried(client, db, make_entry, scripted):
    scripted("not json", "still not json", json.dumps(EMPTY))
    entry = make_entry(TEXT, status="processing")
    ingest.process_entry(db, entry)
    assert entry.status == "failed"
    assert client.post(f"/entries/{entry.id}/retry").json()["status"] == "review"
    assert client.post(f"/entries/{entry.id}/retry").status_code == 409  # only failed entries
