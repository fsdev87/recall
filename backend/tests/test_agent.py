import datetime as dt
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from google.genai import types

from app.models import Commitment, Conflict, Event, ImportantDate
from app.services import agent, search

TODAY = dt.date(2026, 11, 18)
NOW = dt.datetime(2026, 11, 18, 12, tzinfo=dt.timezone.utc)


@pytest.fixture
def memory(db, user_id, make_entry, make_person):
    entry, ali = make_entry("notes"), make_person("Ali")
    common = {"user_id": user_id, "entry_id": entry.id, "source_span": "x"}

    def met(date, phrase="then", modality="happened", status="confirmed", event_type="meeting"):
        db.add(
            Event(
                **common,
                description="meeting",
                event_type=event_type,
                event_date=date,
                date_phrase=phrase,
                modality=modality,
                status=status,
                people=[ali],
            )
        )

    met(dt.date(2026, 10, 5))
    met(dt.date(2026, 11, 17))
    met(None, phrase=None)  # no time given: counts on the recording day
    met(None, phrase="ages ago")  # unresolvable: counts only towards the all-time total
    met(dt.date(2026, 10, 20), event_type="occasion")  # seen, but not a meeting
    met(dt.date(2026, 11, 25), modality="planned")
    met(TODAY, modality="tentative")
    met(dt.date(2026, 11, 1), modality="cancelled")
    for status in ("pending", "rejected", "superseded"):
        met(dt.date(2026, 10, 9), status=status)

    owed = {**common, "direction": "i_owe", "status": "confirmed"}
    db.add(Commitment(**owed, description="notes", counterpart_person_id=ali.id, due_date=dt.date(2026, 11, 16)))
    db.add(Commitment(**owed, description="done one", state="done"))
    db.add(Commitment(**owed, description="someday"))
    db.add(Commitment(**{**owed, "status": "pending"}, description="unreviewed"))
    db.add(ImportantDate(**common, status="confirmed", person_id=ali.id, kind="birthday", month=11, day=25))
    db.commit()
    return SimpleNamespace(entry=entry, ali=ali.id, id=entry.id)


def test_last_seen_ignores_plans(db, user_id, memory):
    result = agent.last_seen(db, user_id, memory.ali, today=TODAY)
    assert (result["date"], result["days_ago"], result["entry_id"]) == ("2026-11-18", 0, memory.id)
    assert result["date_is_recording_day"] is True


def test_last_seen_before(db, user_id, memory):
    result = agent.last_seen(db, user_id, memory.ali, dt.date(2026, 10, 31), today=TODAY)
    assert result["date"] == "2026-10-20"


def test_last_seen_with_no_meetings(db, user_id, make_person):
    assert agent.last_seen(db, user_id, make_person("Nobody").id, today=TODAY) == {"found": False}


def test_count_meetings_uses_current_meetings_that_happened(db, user_id, memory):
    assert agent.count_meetings(db, user_id, memory.ali, today=TODAY)["count"] == 4


def test_count_meetings_in_range(db, user_id, memory):
    start, end = dt.date(2026, 10, 1), dt.date(2026, 10, 31)
    assert agent.count_meetings(db, user_id, memory.ali, start, end, today=TODAY)["count"] == 1


def test_list_meetings_labels_plans_and_leaves_out_cancelled(db, user_id, memory):
    meetings = agent.list_meetings(db, user_id, memory.ali, today=TODAY)["meetings"]
    assert sorted(m["modality"] for m in meetings) == ["happened"] * 4 + ["planned", "tentative"]


def test_list_commitments(db, user_id, memory):
    result = agent.list_commitments(db, user_id, state="open", today=TODAY)
    assert [c["description"] for c in result["commitments"]] == ["notes", "someday"]
    assert result["commitments"][0]["overdue"] is True
    assert result["commitments"][0]["days_until_due"] == -2
    assert agent.list_commitments(db, user_id, person_id=memory.ali, today=TODAY)["count"] == 1
    assert agent.list_commitments(db, user_id, due_before=dt.date(2026, 11, 15), today=TODAY)["count"] == 0


def test_next_occurrence(db, user_id, memory):
    def upcoming(end):
        return agent.next_occurrence(db, user_id, kind="birthday", end=end, today=TODAY)

    assert upcoming(dt.date(2026, 11, 24))["count"] == 0
    assert upcoming(dt.date(2026, 11, 25))["occurrences"][0]["days_until"] == 7


def test_get_person_profile(db, user_id, memory):
    profile = agent.get_person_profile(db, user_id, memory.ali, today=TODAY)
    assert profile["meetings_last_30_days"]["count"] == 2
    assert profile["open_commitments"]["count"] == 1
    assert len(profile["important_dates"]) == 1


def test_corrected_fact_replaces_the_old_one(db, user_id, memory):
    old = db.query(ImportantDate).one()
    fields = {"user_id": user_id, "entry_id": memory.id, "source_span": "x", "person_id": memory.ali, "kind": "birthday"}
    new = ImportantDate(**fields, month=11, day=26, status="pending", version=2, supersedes_id=old.id)
    db.add(new)
    db.commit()

    def days():
        found = agent.get_important_dates(db, user_id, memory.ali, today=TODAY)
        return [d["day"] for d in found["important_dates"]]

    assert days() == [25]  # an unconfirmed edit hides nothing
    new.status = "confirmed"
    db.commit()
    assert days() == [26]


def test_resolved_dates_do_not_carry_stale_phrases(db, user_id, make_entry, make_person):
    entry, sara = make_entry("notes", recorded="2026-10-07T10:00:00"), make_person("Sara")
    common = {"user_id": user_id, "entry_id": entry.id, "source_span": "x", "status": "confirmed"}
    for when, phrase in ((dt.date(2026, 10, 6), "last Tuesday"), (None, "before Eid")):
        met = {"event_type": "meeting", "modality": "happened", "event_date": when}
        db.add(Event(**common, **met, description="met", date_phrase=phrase, people=[sara]))
        db.add(Commitment(**common, description="call", direction="i_owe", due_date=when, date_phrase=phrase))
    db.commit()

    seen = agent.last_seen(db, user_id, sara.id, today=TODAY)
    meetings = agent.count_meetings(db, user_id, sara.id, today=TODAY)
    owed = agent.list_commitments(db, user_id, today=TODAY)

    assert "last Tuesday" not in str((seen, meetings, owed))
    for dated, undated in (meetings["meetings"], owed["commitments"]):
        assert dated["undated_note"] is None
        assert undated["undated_note"] == 'no exact date; on 2026-10-07 you said "before Eid"'


def test_search_entries_returns_current_facts_only(db, user_id, memory, monkeypatch):
    monkeypatch.setattr(search, "hybrid_search", lambda *args: [memory.entry])
    result = agent.search_entries(db, user_id, "Ali", today=TODAY)["results"][0]
    assert result["entry_id"] == memory.id
    found = [fact.get("date") for fact in result["current_facts"]]
    assert "2026-10-05" in found
    assert "2026-10-09" not in found


# ---------- What the model is allowed to pass ----------


@pytest.mark.parametrize(
    "question, phrase, count",
    [
        ("How often did I meet Ali last month?", "last month", 1),
        ("How often since October did I meet Ali?", "October", 3),
        ("Meetings I had with Ali between October and November?", "between October and November", 3),
        ("How often before November did I meet Ali?", "November", 1),
        ("How often before November did I meet Ali?", "before November", 1),
        ("How often after October did I meet Ali?", "October", 2),
    ],
)
def test_periods_are_resolved_in_code(db, user_id, memory, question, phrase, count):
    turn = agent.Turn(question, NOW, allowed_people={memory.ali})
    period = agent.run_tool(db, user_id, turn, "resolve_time_range", {"phrase": phrase})
    args = {"person_id": memory.ali, "start": period["start"], "end": period["end"]}
    assert agent.run_tool(db, user_id, turn, "count_meetings", args)["count"] == count


@pytest.mark.parametrize("phrase, count", [("next week", 1), ("this week", 0), ("30 days", 1)])
def test_birthday_windows(db, user_id, memory, phrase, count):
    turn = agent.Turn(f"Whose birthday is due in {phrase}?", NOW)
    period = agent.run_tool(db, user_id, turn, "resolve_time_range", {"phrase": phrase})
    args = {"start": period["start"], "end": period["end"]}
    assert agent.run_tool(db, user_id, turn, "next_occurrence", args)["count"] == count


def test_date_computed_by_the_model_is_rejected(db, user_id, memory):
    turn = agent.Turn("How often last month?", NOW, allowed_people={memory.ali})
    with pytest.raises(ValueError, match="word for word"):
        agent.run_tool(db, user_id, turn, "resolve_time_range", {"phrase": "2026-10-01"})
    with pytest.raises(ValueError, match="resolve_time_range"):
        agent.run_tool(db, user_id, turn, "count_meetings", {"person_id": memory.ali, "start": "2026-10-01"})


def test_guessed_person_id_is_rejected(db, user_id, memory):
    with pytest.raises(ValueError, match="resolve_person"):
        agent.run_tool(db, user_id, agent.Turn("?", NOW), "last_seen", {"person_id": memory.ali})


@pytest.mark.parametrize("mode, tool", [("sql_only", "search_entries"), ("rag_only", "last_seen")])
def test_modes_limit_the_tools(db, user_id, mode, tool):
    with pytest.raises(ValueError, match="not available"):
        agent.run_tool(db, user_id, agent.Turn("?", NOW, mode), tool, {})


def test_the_agent_has_exactly_the_spec_tools_and_no_writers():
    assert agent.ALL_TOOLS == {
        "resolve_time_range", "resolve_person", "last_seen", "list_meetings", "count_meetings",
        "get_important_dates", "next_occurrence", "list_commitments", "get_person_profile", "list_conflicts",
        "search_entries",
    }


@pytest.mark.parametrize(
    "used, mode, route",
    [
        (["resolve_person", "last_seen"], "agent", "sql"),
        (["search_entries"], "agent", "rag"),
        (["last_seen", "search_entries"], "agent", "both"),
        (["resolve_person"], "rag_only", "rag"),
    ],
)
def test_route(used, mode, route):
    assert agent.route_of(used, mode) == route


# ---------- Loop ----------


def reply(text=None, call=None, **args):
    if call:
        part = types.Part(function_call=types.FunctionCall(id="c1", name=call, args=args))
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


@pytest.fixture
def seen_ali(memory):
    return reply(call="resolve_person", name="Ali"), reply(call="last_seen", person_id=memory.ali)


def test_answer_with_a_valid_citation(db, user_id, memory, scripted, seen_ali):
    scripted(*seen_ali, reply(f"Recently [entry:{memory.id}]"))
    result = agent.answer_question(db, user_id, "When did I see Ali?")
    assert (result["answer_type"], result["route"]) == ("full", "sql")
    assert result["citations"][0]["entry_id"] == memory.id


def test_invented_citations_are_dropped(db, user_id, memory, scripted, seen_ali):
    scripted(*seen_ali, reply(f"Recently [entry:{memory.id}] [entry:999]."))
    result = agent.answer_question(db, user_id, "When did I see Ali?")
    assert result["answer"] == f"Recently [entry:{memory.id}]."


@pytest.mark.parametrize("answer", ["Yesterday.", "Yesterday [entry:999]"])
def test_answers_without_a_valid_citation_are_refused(db, user_id, memory, scripted, seen_ali, answer):
    scripted(*seen_ali, reply(answer), reply(answer))
    result = agent.answer_question(db, user_id, "When did I see Ali?")
    assert (result["answer"], result["answer_type"]) == (agent.NO_EVIDENCE, "unknown")


def test_no_evidence_means_dont_know(db, user_id, scripted):
    scripted(reply(call="resolve_person", name="Ali"), reply("Probably yesterday [entry:1]"))
    assert agent.answer_question(db, user_id, "When did I see Ali?")["answer"] == agent.NO_EVIDENCE


def test_partial_answer(db, user_id, memory, scripted, seen_ali):
    scripted(*seen_ali, reply(f"[partial] On Wednesday [entry:{memory.id}]. The place is not recorded."))
    result = agent.answer_question(db, user_id, "When and where did I see Ali?")
    assert result["answer_type"] == "partial"
    assert "[partial]" not in result["answer"]


def test_ambiguous_name_asks_the_user(db, user_id, make_person, scripted):
    make_person("Hamza", "uni")
    make_person("Hamza", "cousin")
    scripted(reply(call="resolve_person", name="Hamza"))
    result = agent.answer_question(db, user_id, "When did I see Hamza?")
    assert result["answer"] == "Which Hamza: Hamza (uni) or Hamza (cousin)?"
    assert (result["answer_type"], len(result["options"])) == ("clarify", 2)


def test_conflicts_show_both_values(db, user_id, memory, make_entry, scripted):
    second = make_entry("another note")
    first = db.query(ImportantDate).one()
    other = ImportantDate(user_id=user_id, entry_id=second.id, source_span="x", status="confirmed",
                          person_id=memory.ali, kind="birthday", month=11, day=26)
    db.add(other)
    db.flush()
    db.add(Conflict(user_id=user_id, fact_type="important_date", fact_a_id=first.id, fact_b_id=other.id, field="day"))
    db.commit()
    scripted(
        reply(call="resolve_person", name="Ali"),
        reply(call="get_important_dates", person_id=memory.ali),
        reply(f"25 November [entry:{memory.id}]"),
    )
    result = agent.answer_question(db, user_id, "When is Ali's birthday?")
    assert result["answer_type"] == "conflict"
    assert "day 25" in result["answer"] and "day 26" in result["answer"]
    assert {c["entry_id"] for c in result["citations"]} == {memory.id, second.id}


def test_at_most_five_tool_calls(db, user_id, memory, scripted):
    scripted(*[reply(call="resolve_person", name="Ali")] * (agent.MAX_TOOL_CALLS + 3))
    result = agent.answer_question(db, user_id, "Ali?")
    assert len(result["tools_used"]) == agent.MAX_TOOL_CALLS
