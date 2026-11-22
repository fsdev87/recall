import datetime as dt
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from google.genai import types

from app.models import Birthday, Event, Promise
from app.services import agent, people, search

TODAY = dt.date(2026, 11, 18)
NOW = dt.datetime(2026, 11, 18, 12, tzinfo=dt.timezone.utc)


@pytest.fixture
def memory(db, user_id, make_entry):
    entry = make_entry("notes")
    common = {"user_id": user_id, "entry_id": entry.id}
    ali = people.resolve_person(db, user_id, "Ali")

    def met(date, span="met Ali", phrase="then"):
        db.add(
            Event(
                **common,
                description="meeting",
                event_date=date,
                date_phrase=phrase,
                source_span=span,
                people=[ali],
            )
        )

    met(dt.date(2026, 10, 5))
    met(dt.date(2026, 11, 17))
    met(None, phrase=None)  # no time given: counts on the recording day
    met(None, phrase="ages ago")  # unresolvable: counts only towards the all-time total
    met(dt.date(2026, 11, 25), span="I will meet Ali")
    met(TODAY, span="I'm meeting Ali tonight")
    met(None, span="I will meet Ali", phrase=None)
    db.add(Promise(**common, source_span="x", description="notes", to_person_id=ali.id, due_date=dt.date(2026, 11, 16)))
    db.add(Promise(**common, source_span="x", description="done one", status="done"))
    db.add(Promise(**common, source_span="x", description="someday"))
    db.add(Birthday(**common, source_span="x", person_id=ali.id, month=11, day=25))
    db.commit()
    return entry


def test_last_seen_ignores_plans(db, user_id, memory):
    result = agent.last_seen(db, user_id, "Ali bhai", today=TODAY)
    assert (result["date"], result["days_ago"], result["entry_id"]) == ("2026-11-18", 0, memory.id)
    assert result["date_is_recording_day"] is True


def test_resolved_dates_do_not_carry_stale_phrases(db, user_id, make_entry):
    entry = make_entry("notes", recorded="2026-10-07T10:00:00")
    common = {"user_id": user_id, "entry_id": entry.id, "source_span": "met Sara"}
    sara = people.resolve_person(db, user_id, "Sara")
    for when, phrase in ((dt.date(2026, 10, 6), "last Tuesday"), (None, "before Eid")):
        db.add(Event(**common, description="met", event_date=when, date_phrase=phrase, people=[sara]))
        db.add(Promise(**common, description="call", due_date=when, date_phrase=phrase))
    db.commit()

    seen = agent.last_seen(db, user_id, "Sara", today=TODAY)
    meetings = agent.count_meetings(db, user_id, "Sara", today=TODAY)
    promises = agent.list_open_promises(db, user_id, today=TODAY)

    assert "last Tuesday" not in str((seen, meetings, promises))
    for dated, undated in (meetings["meetings"], promises["promises"]):
        assert dated["undated_note"] is None
        assert undated["undated_note"] == 'no exact date; on 2026-10-07 you said "before Eid"'


def test_last_seen_unknown_person(db, user_id, memory):
    assert agent.last_seen(db, user_id, "Nobody", today=TODAY) == {"found": False}


def test_count_meetings(db, user_id, memory):
    assert agent.count_meetings(db, user_id, "Ali", today=TODAY)["count"] == 4


def test_count_meetings_in_range(db, user_id, memory):
    start, end = dt.date(2026, 10, 1), dt.date(2026, 10, 31)
    assert agent.count_meetings(db, user_id, "Ali", start, end, today=TODAY)["count"] == 1


def test_list_open_promises(db, user_id, memory):
    result = agent.list_open_promises(db, user_id, today=TODAY)
    assert [p["description"] for p in result["promises"]] == ["notes", "someday"]
    assert result["promises"][0]["overdue"] is True
    assert result["promises"][0]["days_until_due"] == -2
    assert agent.list_open_promises(db, user_id, "Ali", today=TODAY)["count"] == 1


def test_get_upcoming_birthdays(db, user_id, memory):
    assert agent.get_upcoming_birthdays(db, user_id, 6, today=TODAY)["count"] == 0
    assert agent.get_upcoming_birthdays(db, user_id, 7, today=TODAY)["birthdays"][0]["days_until"] == 7


def test_search_entries_returns_resolved_dates(db, user_id, memory, monkeypatch):
    monkeypatch.setattr(search, "hybrid_search", lambda *args: [memory])
    result = agent.search_entries(db, user_id, "Ali")["results"][0]
    assert result["entry_id"] == memory.id
    assert "2026-10-05" in [e["date"] for e in result["events"]]


@pytest.mark.parametrize(
    "question, args, count",
    [
        ("How often did I meet Ali last month?", {"start_date": "last month"}, 1),
        ("How often since October did I meet Ali?", {"start_date": "October"}, 3),
        ("Meetings with Ali between October and November?", {"start_date": "October", "end_date": "November"}, 3),
        ("How often did I meet Ali?", {}, 4),
        ("How often before November did I meet Ali?", {"end_date": "November"}, 1),
        ("How often before November did I meet Ali?", {"start_date": "before November"}, 1),
        ("How often after October did I meet Ali?", {"start_date": "October"}, 2),
    ],
)
def test_periods_are_resolved_in_code(db, user_id, memory, question, args, count):
    result = agent.run_tool(db, user_id, question, "count_meetings", {"person_name": "Ali", **args}, NOW)
    assert result["count"] == count


def test_date_computed_by_the_model_is_rejected(db, user_id, memory):
    args = {"person_name": "Ali", "start_date": "2026-10-01"}
    with pytest.raises(ValueError, match="word for word"):
        agent.run_tool(db, user_id, "How often last month?", "count_meetings", args, NOW)


@pytest.mark.parametrize(
    "question, days, count",
    [("birthdays next week?", "next week", 1), ("birthdays this week?", "this week", 0), ("next 30 days?", "30", 1)],
)
def test_birthday_windows(db, user_id, memory, question, days, count):
    assert agent.run_tool(db, user_id, question, "get_upcoming_birthdays", {"days": days}, NOW)["count"] == count


def _reply(text=None, call=None):
    if call:
        part = types.Part(function_call=types.FunctionCall(id="c1", name=call, args={"person_name": "Ali"}))
    else:
        part = types.Part(text=text)
    content = types.Content(role="model", parts=[part])
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


@pytest.fixture
def scripted(monkeypatch):
    @contextmanager
    def no_log(*args, **kwargs):
        yield SimpleNamespace()

    monkeypatch.setattr(agent, "record_call", no_log)

    def script(*replies):
        remaining = iter(replies)
        monkeypatch.setattr(agent.llm, "generate", lambda *args: next(remaining))

    return script


def test_answer_with_a_valid_citation(db, user_id, memory, scripted):
    scripted(_reply(call="last_seen"), _reply(f"Recently [entry:{memory.id}]"))
    result = agent.answer_question(db, user_id, "When did I see Ali?")
    assert result["citations"][0]["entry_id"] == memory.id


@pytest.mark.parametrize("answer", ["Yesterday.", "Yesterday [entry:999]"])
def test_uncited_or_invented_citations_are_refused(db, user_id, memory, scripted, answer):
    scripted(_reply(call="last_seen"), _reply(answer), _reply(answer))
    assert agent.answer_question(db, user_id, "When did I see Ali?")["answer"] == agent.NO_EVIDENCE


def test_no_evidence_means_dont_know(db, user_id, scripted):
    scripted(_reply(call="last_seen"), _reply("Probably yesterday [entry:1]"))
    assert agent.answer_question(db, user_id, "When did I see Ali?")["answer"] == agent.NO_EVIDENCE
