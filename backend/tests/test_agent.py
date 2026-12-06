import datetime as dt
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest
from google.genai import types

from app.models import Commitment, Conflict, Entry, EntryRevision, Event, ImportantDate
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
    assert sorted(m["modality"] for m in meetings) == ["happened"] * 5 + ["planned", "tentative"]
    assert [m["event_type"] for m in meetings].count("occasion") == 1  # listed here, not counted as a meeting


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


def test_fact_history_gives_the_original_and_each_change(db, user_id, memory, make_person):
    old = db.query(ImportantDate).one()
    old.status = "superseded"
    fields = {"user_id": user_id, "entry_id": memory.id, "person_id": memory.ali, "kind": "birthday"}
    db.add(ImportantDate(**fields, source_span="actually the 26th", month=11, day=26, status="confirmed",
                         version=2, supersedes_id=old.id, change_reason="correction"))
    entry = db.get(Entry, memory.id)
    db.add(EntryRevision(entry_id=entry.id, raw_text="the first wording"))
    db.commit()
    found = agent.fact_history(db, user_id, memory.ali, today=TODAY)
    change = found["changed_facts"][0]
    assert (change["original"]["day"], change["now"]["day"], change["changes"]) == (25, 26, 1)
    assert change["now"]["change_reason"] == "correction"
    assert found["edited_entries"][0]["originally_said"] == "the first wording"
    other = make_person("Nobody")
    assert agent.fact_history(db, user_id, other.id, today=TODAY) == {
        "found": False, "changed_facts": [], "edited_entries": []}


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
        "search_entries", "fact_history",
    }
    assert "fact_history" not in agent.MODE_TOOLS["sql_only"] | agent.MODE_TOOLS["rag_only"]  # A3 baselines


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
        yield SimpleNamespace(latency_ms=None)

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
    assert "25 November" in result["answer"] and "26 November" in result["answer"]
    assert {c["entry_id"] for c in result["citations"]} == {memory.id, second.id}


def test_at_most_five_tool_calls(db, user_id, memory, scripted):
    scripted(*[reply(call="resolve_person", name="Ali")] * (agent.MAX_TOOL_CALLS + 3))
    result = agent.answer_question(db, user_id, "Ali?")
    assert len(result["tools_used"]) == agent.MAX_TOOL_CALLS


# ---------- Every tool in SPEC 7.3 ----------


def test_resolve_time_range_tool(db, user_id):
    turn = agent.Turn("What did I do last month?", NOW)
    found = agent.run_tool(db, user_id, turn, "resolve_time_range", {"phrase": "last month"})
    assert found == {"resolved": True, "start": "2026-10-01", "end": "2026-10-31"}
    assert turn.allowed_dates == {"2026-10-01", "2026-10-31"}


def test_an_anchor_without_a_date_has_no_range(db, user_id):
    anchors = [SimpleNamespace(name="Eid", aliases=[], date=None)]
    turn = agent.Turn("What happens after Eid?", NOW, anchors=anchors)
    assert agent.run_tool(db, user_id, turn, "resolve_time_range", {"phrase": "after Eid"})["resolved"] is False


def test_resolve_person_tool(db, user_id, make_person):
    ali = make_person("Ali")
    make_person("Hamza", "uni")
    make_person("Hamza", "cousin")
    assert agent.resolve_person(db, user_id, "Ali bhai")["person_id"] == ali.id
    assert agent.resolve_person(db, user_id, "Hamza")["status"] == "ambiguous"
    assert agent.resolve_person(db, user_id, "Zara") == {"status": "not_found"}


def test_list_meetings_for_everyone_in_a_range(db, user_id, memory):
    found = agent.list_meetings(db, user_id, None, TODAY, dt.date(2026, 11, 30), today=TODAY)["meetings"]
    assert sorted(m["modality"] for m in found) == ["happened", "planned", "tentative"]
    planned = next(m for m in found if m["modality"] == "planned")
    assert (planned["weekday"], planned["when"]) == ("Wednesday", "upcoming")


def test_profile_lists_upcoming_events(db, user_id, memory):
    upcoming = agent.get_person_profile(db, user_id, memory.ali, today=TODAY)["upcoming_events"]
    assert {"planned", "tentative"} <= {event["modality"] for event in upcoming}


def test_get_important_dates_tool(db, user_id, memory, make_person):
    found = agent.get_important_dates(db, user_id, memory.ali, today=TODAY)["important_dates"][0]
    assert (found["date_text"], found["next_date"], found["days_until"]) == ("25 November", "2026-11-25", 7)
    assert agent.get_important_dates(db, user_id, make_person("Nobody").id, today=TODAY)["found"] is False


def test_list_conflicts_tool(db, user_id, memory, make_person):
    first = db.query(ImportantDate).one()
    fields = {"user_id": user_id, "entry_id": memory.id, "source_span": "x", "status": "confirmed"}
    other = ImportantDate(**fields, person_id=memory.ali, kind="birthday", month=11, day=26)
    db.add(other)
    db.flush()
    db.add(Conflict(user_id=user_id, fact_type="important_date", fact_a_id=first.id, fact_b_id=other.id, field="day"))
    db.commit()
    assert len(agent.list_conflicts(db, user_id, memory.ali, today=TODAY)["conflicts"]) == 1
    assert agent.list_conflicts(db, user_id, make_person("Nobody").id, today=TODAY)["found"] is False


def test_tools_see_only_this_users_facts(db, memory):
    import uuid

    stranger = uuid.uuid4()
    assert agent.list_meetings(db, stranger, today=TODAY)["found"] is False
    assert agent.list_commitments(db, stranger, today=TODAY)["found"] is False
    assert agent.next_occurrence(db, stranger, today=TODAY)["found"] is False
    assert agent.get_person_profile(db, stranger, memory.ali, today=TODAY) == {"found": False}


def test_route_tools_and_latency_are_logged(db, user_id, memory, scripted, seen_ali, monkeypatch):
    logged = []
    monkeypatch.setattr(agent, "log_route", lambda *args: logged.append(args))
    scripted(*seen_ali, reply(f"Recently [entry:{memory.id}]"))
    result = agent.answer_question(db, user_id, "When did I see Ali?")
    mode, route, used, latency_ms, version = logged[0]
    assert (mode, route, used, version) == ("agent", "sql", ["resolve_person", "last_seen"], agent.PROMPT_VERSION)
    assert latency_ms == result["latency_ms"]


@pytest.mark.parametrize(
    "written, expected",
    [
        ("On Friday 21 November 2026 you walked", "On Saturday 21 November 2026 you walked"),
        ("Monday, 24 November 2026", "Tuesday, 24 November 2026"),
        ("on Tuesday 17 November 2026", "on Tuesday 17 November 2026"),
        ("on Friday 31 November 2026", "on Friday 31 November 2026"),
        ("on Friday", "on Friday"),
    ],
)
def test_weekdays_come_from_the_calendar(written, expected):
    assert agent.fix_weekdays(written) == expected


@pytest.mark.parametrize(
    "answer, gap",
    [
        ("Sara wants a Kindle. Her birthday is not recorded in your entries.", True),
        ("Sara wants a Kindle; her birthday isn't mentioned.", True),
        ("I don't have her birthday.", True),
        ("Sara ki birthday entries mein nahi hai.", True),
        ("Sara might visit on Friday; it is not confirmed.", False),
        ("The date was recorded on 17 November 2026.", False),
        ("Ali recommended Monal.", False),
    ],
)
def test_an_admitted_gap_is_partial(answer, gap):
    assert agent.admits_a_gap(answer) is gap


def test_calls_are_logged_without_waiting(monkeypatch, logged_calls):
    from app.services import calls

    queued = []
    monkeypatch.setattr(calls, "submit", lambda write, row: queued.append((write, row)))
    with calls.record_call("probe"):
        pass
    assert logged_calls == []
    write, row = queued[0]
    write(row)
    assert [r.kind for r in logged_calls] == ["probe"]


# ---------- Latency work (D78): same answers, less waiting ----------


def test_the_gate_stops_before_any_tool(db, user_id, memory, scripted, seen_ali, monkeypatch):
    ran = []
    monkeypatch.setattr(agent, "run_tool", lambda *args: ran.append(args[3]) or {})
    scripted(*seen_ali, reply(f"Recently [entry:{memory.id}]"))
    assert agent.answer_question(db, user_id, "When did I see Ali?", gate=lambda: False) is None
    assert ran == []  # a correction costs one unused model call and never a tool


def test_the_gate_lets_a_question_through(db, user_id, memory, scripted, seen_ali):
    scripted(*seen_ali, reply(f"Recently [entry:{memory.id}]"))
    result = agent.answer_question(db, user_id, "When did I see Ali?", gate=lambda: True)
    assert result["answer_type"] == "full"


def test_tool_results_keep_call_order(db, user_id, memory):
    turn = agent.Turn("When did I see Ali last week?", NOW, "agent", [])
    calls = [types.FunctionCall(id="a", name="resolve_time_range", args={"phrase": "last week"}),
             types.FunctionCall(id="b", name="resolve_person", args={"name": "Ali"})]
    first, second = agent.run_tools(db, user_id, turn, calls)  # SQLite: one at a time, in order
    assert "error" not in first and first.get("status") is None
    assert second["status"] == "resolved" and second["person_id"] == memory.ali


class OneAtATime:
    """Stands in for the thread pool: each call is checked against the turn as it was before the turn,
    exactly as when they run at once, but deterministically."""

    def __init__(self, **_):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def map(self, work, items):
        return [work(item) for item in items]


def test_a_call_refused_beside_an_earlier_one_runs_again_after_it(db, user_id, memory, monkeypatch):
    """On Postgres a turn's calls run together; a call that needed an earlier result is run again after it."""
    turn = agent.Turn("When did I see Ali?", NOW, "agent", [])
    calls = [types.FunctionCall(id="a", name="resolve_person", args={"name": "Ali"}),
             types.FunctionCall(id="b", name="last_seen", args={"person_id": memory.ali})]
    monkeypatch.setattr(type(db.get_bind().dialect), "name", "postgresql", raising=False)
    monkeypatch.setattr(agent, "ThreadPoolExecutor", OneAtATime)
    monkeypatch.setattr(agent, "Session", lambda bind: nullcontext(db))
    first, second = agent.run_tools(db, user_id, turn, calls)
    assert first["status"] == "resolved"
    assert "error" not in second  # refused beside resolve_person (Ali's id was unknown), then run after it
