"""P3: conflicts, corrections, calendar approvals, merge and split, deletion, export (SPEC 6.6 to 6.9)."""

import datetime as dt
import json
from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError
from sqlalchemy import func, select

from app.models import (
    AuditLog,
    CalendarSuggestion,
    Commitment,
    Conflict,
    Entry,
    Event,
    Mention,
    PendingCorrection,
    Person,
)
from app.services import calendar, conflicts, corrections, dates, intent
from app.services.facts import current


class FakeCalendar:
    """Google's rules that matter here: ids are unique, and a missing event is a 404."""

    def __init__(self):
        self.events, self.writes, self.down = {}, [], False

    def insert(self, calendarId, body):
        return self._run("insert", body["id"], body, must_exist=False)

    def update(self, calendarId, eventId, body):
        return self._run("update", eventId, body, must_exist=True)

    def delete(self, calendarId, eventId):
        return self._run("delete", eventId, None, must_exist=True)

    def _run(self, action, event_id, body, must_exist):
        def execute():
            self.writes.append(action)
            if self.down:
                raise HttpError(SimpleNamespace(status=500, reason="down"), b"{}")
            if must_exist != (event_id in self.events):
                raise HttpError(SimpleNamespace(status=404 if must_exist else 409, reason="no"), b"{}")
            if body is None:
                del self.events[event_id]
            else:
                self.events[event_id] = body
            return {"id": event_id}

        return SimpleNamespace(execute=execute)


@pytest.fixture(autouse=True)
def google(monkeypatch):
    fake = FakeCalendar()
    monkeypatch.setattr(calendar, "is_configured", lambda: True)
    monkeypatch.setattr(calendar, "_service", lambda: SimpleNamespace(events=lambda: fake))
    monkeypatch.setattr(dates, "today", lambda: dt.date(2026, 11, 22))
    return fake


@pytest.fixture
def says(client, monkeypatch):
    """POST /ask with the two LLM answers given: the label and the chosen fact."""

    def run(text, label, names=(), fact=None, field=None, new=None, old=None, others=()):
        monkeypatch.setattr(intent, "classify", lambda _: intent.Intent(intent=label, names=list(names)))
        target = corrections.Target(fact=fact, others=list(others), field=field, new=new, old=old)
        monkeypatch.setattr(corrections, "_choose", lambda text, shown: target)
        response = client.post("/ask", json={"text": text})
        assert response.status_code == 200, response.text
        return response.json()

    return run


@pytest.fixture
def remember(capture, commit):
    def run(text, recorded="2026-11-18T14:00:00", **extraction):
        return commit(capture(text, recorded, **extraction))

    return run


def planned(text, *people, phrase=None, description="project meeting", modality="planned"):
    return {
        "description": description, "event_type": "meeting", "people": list(people), "modality": modality,
        "date_phrase": phrase, "source_span": text,
    }


def promise(text, description, who=None, phrase=None, direction="i_owe"):
    return {"description": description, "direction": direction, "counterpart": who, "date_phrase": phrase, "source_span": text}


def birthday(text, who, phrase):
    return {"person": who, "kind": "birthday", "date_phrase": phrase, "source_span": text}


def rows(db, model, *where):
    db.expire_all()
    return db.scalars(select(model).where(*where).order_by(model.id)).all()


def current_rows(db, model):
    return rows(db, model, current(model))


@pytest.fixture
def meeting(remember):
    text = "Project meeting with Ali on Tuesday"
    return remember(text, events=[planned(text, "Ali", phrase="Tuesday")])["events"][0]


def approve(client, suggestion_id, expect=200):
    response = client.post(f"/suggestions/{suggestion_id}/approve")
    assert response.status_code == expect, response.text
    return response.json()


def only_suggestion(client, status="suggested"):
    found = client.get("/suggestions", params={"status": status}).json()
    assert len(found) == 1, found
    return found[0]


# ---------- Conflicts (6.6) ----------


@pytest.fixture
def two_birthdays(db, remember):
    remember("Sara's birthday is 5 March", important_dates=[birthday("Sara's birthday is 5 March", "Sara", "5 March")])
    remember("Sara's birthday is 6 March", important_dates=[birthday("Sara's birthday is 6 March", "Sara", "6 March")])
    return rows(db, Conflict)


def test_two_birthdays_of_one_person_conflict(client, two_birthdays):
    assert [(c.fact_type, c.field, c.status) for c in two_birthdays] == [("important_date", "day", "open")]
    shown = client.get("/conflicts", params={"status": "open"}).json()[0]
    assert (shown["fact_a"]["day"], shown["fact_b"]["day"]) == (5, 6)


@pytest.mark.parametrize("resolution, kept", [("a", [5]), ("b", [6]), ("both_valid", [5, 6])])
def test_only_the_user_resolves_a_conflict(client, db, two_birthdays, resolution, kept):
    from app.models import ImportantDate

    assert sorted(d.day for d in current_rows(db, ImportantDate)) == [5, 6]  # R6: nothing was picked
    response = client.post(f"/conflicts/{two_birthdays[0].id}/resolve", json={"resolution": resolution})
    assert response.json()["status"] == "resolved"
    assert sorted(d.day for d in current_rows(db, ImportantDate)) == kept


def test_resolving_by_editing(client, db, two_birthdays):
    from app.models import ImportantDate

    edit = {"type": "important_date", "id": two_birthdays[0].fact_a_id, "changes": {"day": 7}}
    response = client.post(f"/conflicts/{two_birthdays[0].id}/resolve", json={"resolution": "edited", "edit": edit})
    assert response.status_code == 200
    assert [d.day for d in current_rows(db, ImportantDate)] == [7]
    assert rows(db, Conflict, Conflict.status == "open") == []


def test_an_edit_that_removes_the_disagreement_closes_the_conflict(client, db, two_birthdays):
    assert client.patch(f"/facts/important_date/{two_birthdays[0].fact_b_id}", json={"day": 5}).status_code == 200
    assert [c.resolution for c in rows(db, Conflict)] == ["edited"]


def test_birthdays_of_two_people_do_not_conflict(db, remember):
    remember("Sara's birthday is 5 March", important_dates=[birthday("Sara's birthday is 5 March", "Sara", "5 March")])
    remember("Ali's birthday is 6 March", important_dates=[birthday("Ali's birthday is 6 March", "Ali", "6 March")])
    assert rows(db, Conflict) == []


def test_one_event_with_two_dates_conflicts(db, remember, meeting):
    text = "Project meeting with Ali is on Wednesday"
    remember(text, events=[planned(text, "Ali", phrase="Wednesday")])
    assert [c.field for c in rows(db, Conflict)] == ["event_date"]


def test_two_meetings_each_logged_on_its_day_do_not_conflict(db, remember):
    for day, text in ((17, "Met Ali today"), (19, "Met Ali again today")):
        event = planned(text, "Ali", phrase="today", modality="happened", description="met Ali")
        remember(text, f"2026-11-{day}T14:00:00", events=[event])
    assert rows(db, Conflict) == []


def test_open_and_done_versions_of_one_commitment_conflict(client, db, remember):
    first = remember("I'll send Ali notes", commitments=[promise("I'll send Ali notes", "send notes", "Ali")])
    client.post(f"/commitments/{first['commitments'][0]['id']}/done")
    remember("I must send Ali notes", commitments=[promise("I must send Ali notes", "send notes", "Ali")])
    assert [c.field for c in rows(db, Conflict)] == ["state"]


def test_similarity_threshold():
    assert conflicts.similar("a", "b", {"a": [1.0, 0.0], "b": [0.8, 0.6]})
    assert not conflicts.similar("a", "b", {"a": [1.0, 0.0], "b": [0.79, 0.61]})


# ---------- Corrections (6.7) ----------


def test_wednesday_not_tuesday(client, db, says, google, meeting):
    approve(client, only_suggestion(client)["id"])
    answer = says("That meeting was Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}",
                  field="date", new="Wednesday", old="Tuesday")
    assert answer["answer_type"] == "correction_proposed"
    proposal = answer["correction"]
    assert (proposal["old_value"], proposal["new_value"]) == ("2026-11-24", "2026-11-25")
    assert [e.event_date.day for e in current_rows(db, Event)] == [24]  # nothing changes before confirmation

    assert client.post(f"/corrections/{proposal['id']}/apply").json()["status"] == "applied"

    old, new = rows(db, Event)
    assert (old.status, old.version) == ("superseded", 1)
    assert (new.status, new.version, new.supersedes_id, new.change_reason) == ("confirmed", 2, old.id, "correction")
    assert new.event_date == dt.date(2026, 11, 25)
    before, after = rows(db, CalendarSuggestion)
    assert (before.status, after.action, after.status) == ("stale", "update", "suggested")
    assert after.calendar_event_id == before.calendar_event_id
    assert google.writes == ["insert"]  # R3: the update waits for approval

    approve(client, after.id)
    assert len(google.events) == 1
    assert next(iter(google.events.values()))["start"] == {"date": "2026-11-25"}


def test_correcting_before_approval_replaces_the_suggestion(client, db, says, google, meeting):
    answer = says("It is Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}",
                  field="date", new="Wednesday", old="Tuesday")
    client.post(f"/corrections/{answer['correction']['id']}/apply")
    before, after = rows(db, CalendarSuggestion)
    assert (before.status, after.action, after.status) == ("stale", "update", "suggested")
    approve(client, before.id, expect=409)
    approve(client, after.id)
    assert len(google.events) == 1


def test_applying_twice_makes_one_version(client, db, says, meeting):
    answer = says("Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}",
                  field="date", new="Wednesday", old="Tuesday")
    for _ in range(2):
        assert client.post(f"/corrections/{answer['correction']['id']}/apply").status_code == 200
    assert [e.version for e in rows(db, Event)] == [1, 2]


def test_asking_twice_makes_one_proposal(db, says, meeting):
    for _ in range(2):
        says("Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}", field="date",
             new="Wednesday", old="Tuesday")
    assert len(rows(db, PendingCorrection)) == 1


def test_the_stated_old_value_must_match(db, says, meeting):
    answer = says("Wednesday not Monday", "correction", fact=f"event:{meeting['id']}", field="date",
                  new="Wednesday", old="Monday")
    assert answer["answer_type"] == "clarify"
    assert rows(db, PendingCorrection) == []


@pytest.mark.parametrize("fact", ["event:999", None, "commitment:1"])
def test_a_fact_the_code_did_not_offer_is_refused(db, says, meeting, fact):
    answer = says("It was Wednesday", "correction", fact=fact, field="date", new="Wednesday")
    assert answer["correction"] is None and rows(db, PendingCorrection) == []


def test_a_value_not_in_the_message_is_refused(db, says, meeting):
    answer = says("It was the next day", "correction", fact=f"event:{meeting['id']}", field="date", new="2026-11-25")
    assert answer["correction"] is None and rows(db, PendingCorrection) == []


def test_a_proposal_for_a_changed_fact_is_stale(client, says, meeting):
    answer = says("Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}", field="date",
                  new="Wednesday", old="Tuesday")
    client.patch(f"/facts/event/{meeting['id']}", json={"event_date": "2026-11-27"})
    assert client.post(f"/corrections/{answer['correction']['id']}/apply").status_code == 409


def test_dismissing_changes_nothing(client, db, says, meeting):
    answer = says("Wednesday not Tuesday", "correction", fact=f"event:{meeting['id']}", field="date",
                  new="Wednesday", old="Tuesday")
    assert client.post(f"/corrections/{answer['correction']['id']}/dismiss").json()["status"] == "dismissed"
    assert len(rows(db, Event)) == 1


def test_an_ambiguous_name_in_a_correction_asks(db, says, make_person, meeting):
    make_person("Hamza", "uni")
    make_person("Hamza", "cousin")
    answer = says("Meeting with Hamza was Wednesday", "correction", names=["Hamza"])
    assert answer["answer_type"] == "clarify" and len(answer["options"]) == 2


def test_two_equal_targets_are_asked_about(db, says, remember, meeting):
    other = remember("Dinner with Sara on Tuesday",
                     events=[planned("Dinner with Sara on Tuesday", "Sara", phrase="Tuesday", description="dinner")])
    answer = says("That was Wednesday", "correction", fact=f"event:{meeting['id']}", field="date", new="Wednesday",
                  others=[f"event:{other['events'][0]['id']}"])
    assert answer["answer_type"] == "clarify" and len(answer["citations"]) == 2
    assert rows(db, PendingCorrection) == []


@pytest.fixture
def promises(remember):
    notes, book = "I'll send Ali the ML notes", "I'll return Sara's book"
    return (
        remember(notes, commitments=[promise(notes, "send the ML notes", "Ali")])["commitments"][0],
        remember(book, commitments=[promise(book, "return the book", "Sara")])["commitments"][0],
    )


def test_already_sent_proposes_the_right_commitment(client, db, says, promises):
    notes, _ = promises
    answer = says("I already sent those notes", "status_update", fact=f"commitment:{notes['id']}",
                  field="state", new="done")
    proposal = answer["correction"]
    assert (answer["intent"], proposal["fact_id"], proposal["new_value"]) == ("status_update", notes["id"], "done")
    client.post(f"/corrections/{proposal['id']}/apply")
    states = {c.description: c.state for c in current_rows(db, Commitment)}
    assert states == {"send the ML notes": "done", "return the book": "open"}


def test_already_sent_in_an_entry_proposes_the_right_commitment(client, db, remember, promises):
    notes, _ = promises
    text = "I already sent those notes"
    update = {"description": "sent the notes", "refers_to": "commitment", "source_span": text}
    entry = remember(text, status_updates=[update])
    proposal = rows(db, PendingCorrection)[0]
    assert (proposal.fact_id, proposal.field, proposal.new_value) == (notes["id"], "state", "done")
    assert [c.state for c in current_rows(db, Commitment)] == ["open", "open"]  # only a proposal

    client.post(f"/corrections/{proposal.id}/apply")
    done = next(c for c in current_rows(db, Commitment) if c.state == "done")
    assert done.completed_by_entry_id == entry["id"]


def test_an_unclear_status_update_proposes_nothing(db, remember):
    for who in ("Ali", "Sara"):
        text = f"I'll send {who} notes"
        remember(text, commitments=[promise(text, "send notes", who)])
    update = {"description": "sent notes", "refers_to": "commitment", "source_span": "sent notes"}
    remember("sent notes", status_updates=[update])
    assert rows(db, PendingCorrection) == []


@pytest.mark.parametrize(
    "phrase, old, expected",
    [
        ("Wednesday", "2026-11-17", "2026-11-18"),
        ("Monday", "2026-11-17", "2026-11-16"),
        ("Budh", "2026-11-17", "2026-11-18"),
        ("the 14th", "2026-11-17", "2026-11-14"),
        ("2 December", "2026-11-28", "2026-12-02"),
        ("yesterday", "2026-11-17", "2026-11-21"),
    ],
)
def test_corrected_dates_stay_beside_the_old_one(phrase, old, expected):
    now = dt.datetime(2026, 11, 22, 12)
    assert dates.resolve_correction(phrase, dt.date.fromisoformat(old), now) == dt.date.fromisoformat(expected)


def test_a_question_is_not_a_correction(client, db, monkeypatch):
    from app.services import agent

    monkeypatch.setattr(intent, "classify", lambda _: intent.Intent(intent="question", names=[]))
    reply = {"intent": "question", "answer": "x", "answer_type": "unknown", "citations": [], "tools_used": [],
             "route": "sql", "latency_ms": 1, "correction": None, "options": []}
    monkeypatch.setattr(agent, "answer_question", lambda *args, **kwargs: dict(reply))
    assert client.post("/ask", json={"text": "Was it Tuesday?"}).json()["intent"] == "question"
    assert rows(db, PendingCorrection) == []


def test_a_failed_classifier_falls_back_to_question(monkeypatch):
    def down(*args):
        raise RuntimeError("down")

    monkeypatch.setattr(intent.llm, "structured", down)
    assert intent.classify("I sent them").intent == "question"


# ---------- Suggestions and approval (6.9, R3) ----------


def test_approving_twice_creates_one_event(client, google, meeting):
    suggestion = only_suggestion(client)
    first, second = approve(client, suggestion["id"]), approve(client, suggestion["id"])
    assert first["calendar_event_id"] == second["calendar_event_id"]
    assert (len(google.events), google.writes) == (1, ["insert"])


def test_a_lost_acknowledgement_does_not_duplicate(client, db, google, meeting):
    suggestion = only_suggestion(client)
    approve(client, suggestion["id"])
    row = db.get(CalendarSuggestion, suggestion["id"])
    row.status, row.calendar_event_id = "failed", None  # written, but we never recorded it
    db.commit()
    approve(client, suggestion["id"])
    assert len(google.events) == 1


def test_a_failed_write_can_be_retried(client, google, meeting):
    suggestion = only_suggestion(client)
    google.down = True
    approve(client, suggestion["id"], expect=502)
    assert only_suggestion(client, "failed")["id"] == suggestion["id"]
    google.down = False
    assert approve(client, suggestion["id"])["status"] == "created"


def test_nothing_is_written_without_approval(client, google, meeting):
    client.patch(f"/facts/event/{meeting['id']}", json={"event_date": "2026-11-27"})
    client.get("/inbox")
    assert google.writes == []


def test_tentative_events_wishes_and_unclear_dates_are_never_suggested(client, remember):
    maybe, wish, unclear = "Might meet Sara Friday", "Sara wants a Kindle", "Meeting Ali sometime"
    remember(maybe, events=[planned(maybe, "Sara", phrase="Friday")])
    remember(wish, wishes=[{"person": "Sara", "item": "Kindle", "source_span": wish}])
    remember(unclear, events=[planned(unclear, "Ali", phrase="sometime")])
    assert client.get("/suggestions").json() == []


def test_commitments_and_birthdays_are_suggested(client, remember):
    due, born = "I'll pay Ali by Friday", "Sara's birthday is 5 March"
    remember(due, commitments=[promise(due, "pay", "Ali", "by Friday")])
    remember(born, important_dates=[birthday(born, "Sara", "5 March")])
    found = {s["source_fact_type"]: s for s in client.get("/suggestions").json()}
    assert found["commitment"]["start_date"] == "2026-11-20"
    assert found["important_date"]["recurrence"] == "RRULE:FREQ=YEARLY;BYMONTH=3;BYMONTHDAY=5"
    assert found["important_date"]["start_date"] == "2027-03-05"


def test_a_repeated_birthday_is_one_suggestion(client, remember):
    for text in ("Sara's birthday is 5 March", "Remember Sara's birthday, 5 March"):
        remember(text, important_dates=[birthday(text, "Sara", "5 March")])
    only_suggestion(client)


def test_a_new_persons_name_is_in_the_title(client, remember):
    born, due = "Sara's birthday is 5 March", "I'll pay Ali by Friday"
    remember(born, important_dates=[birthday(born, "Sara", "5 March")])
    remember(due, commitments=[promise(due, "pay", "Ali", "by Friday")])
    assert {s["title"] for s in client.get("/suggestions").json()} == {"Sara's birthday", "Due: pay (Ali)"}


def test_a_dismissed_suggestion_stays_dismissed(client, meeting):
    suggestion = only_suggestion(client)
    assert client.post(f"/suggestions/{suggestion['id']}/dismiss").json()["status"] == "dismissed"
    approve(client, suggestion["id"], expect=409)


def test_a_plan_made_tentative_offers_to_remove_its_event(client, google, meeting):
    approve(client, only_suggestion(client)["id"])
    client.patch(f"/facts/event/{meeting['id']}", json={"modality": "tentative"})
    offer = only_suggestion(client)
    assert offer["action"] == "delete" and len(google.events) == 1
    approve(client, offer["id"])
    assert google.events == {}


def test_marking_done_is_idempotent(client, db, promises):
    for _ in range(2):
        assert client.post(f"/commitments/{promises[0]['id']}/done").json()["state"] == "done"
    assert sorted(c.version for c in rows(db, Commitment)) == [1, 1, 2]


# ---------- Dashboard, inbox, facts ----------


def test_dashboard_and_commitment_filters(client, remember, meeting, promises):
    late, back = "I'll pay Bilal by Friday", "Omar will return my pen"
    remember(late, commitments=[promise(late, "pay", "Bilal", "by Friday")])
    remember(back, commitments=[promise(back, "return pen", "Omar", direction="owed_to_me")])
    client.post(f"/commitments/{promises[1]['id']}/done")
    board = client.get("/dashboard").json()
    assert [c["description"] for c in board["overdue"]] == ["pay"]
    assert [c["description"] for c in board["owed_to_me"]] == ["return pen"]
    assert [c["description"] for c in board["completed"]] == ["return the book"]
    assert [e["id"] for e in board["upcoming_events"]] == [meeting["id"]]
    assert len(client.get("/commitments", params={"state": "open", "direction": "i_owe"}).json()) == 2


def test_inbox(client, capture, two_birthdays):
    waiting = capture("Something new")
    box = client.get("/inbox").json()
    assert [e["id"] for e in box["entries"]] == [waiting["id"]]
    assert len(box["conflicts"]) == 1 and len(box["suggestions"]) == 2


def test_an_edit_is_a_new_version_with_history_and_audit(client, db, meeting):
    new = client.patch(f"/facts/event/{meeting['id']}", json={"description": "design review"}).json()
    history = client.get(f"/facts/event/{new['id']}/history").json()
    assert [(v["version"], v["description"]) for v in history] == [(1, "project meeting"), (2, "design review")]
    assert rows(db, AuditLog, AuditLog.action == "fact.user_edit")
    assert client.patch(f"/facts/event/{meeting['id']}", json={"description": "late"}).status_code == 409


# ---------- People ----------


@pytest.fixture
def two_alis(remember, db):
    one, two = "Met Ali and I'll send Ali notes", "Aly wants tea, Aly's birthday is 5 March"
    remember(one, events=[planned(one, "Ali", modality="happened")], commitments=[promise(one, "send notes", "Ali")])
    remember(two, wishes=[{"person": "Aly", "item": "tea", "source_span": "Aly wants tea"}],
             important_dates=[birthday("Aly's birthday is 5 March", "Aly", "5 March")])
    return {p.display_name: p.id for p in rows(db, Person)}


def test_merge_keeps_every_fact(client, db, two_alis):
    kept, gone = two_alis["Ali"], two_alis["Aly"]
    merged = client.post(f"/people/{kept}/merge", json={"other_id": gone}).json()
    assert merged["aliases"] == ["ali", "aly"]
    assert [p["id"] for p in client.get("/people").json()] == [kept]
    page = client.get(f"/people/{kept}").json()
    sections = ("important_dates", "wishes", "open_commitments", "recent_interactions")
    assert [len(page[name]) for name in sections] == [1, 1, 1, 1]
    assert {m.person_id for m in rows(db, Mention)} == {kept}
    assert client.get(f"/people/{gone}").status_code == 404


def test_merging_two_birthdays_raises_a_conflict(client, db, remember):
    for who, day in (("Saira", "5 March"), ("Sana", "6 March")):
        text = f"{who}'s birthday is {day}"
        remember(text, important_dates=[birthday(text, who, day)])
    first, second = rows(db, Person)
    client.post(f"/people/{first.id}/merge", json={"other_id": second.id})
    assert [c.field for c in rows(db, Conflict)] == ["day"]


def test_split_keeps_every_fact(client, db, remember):
    one, two = "Met Ali. Ali wants tea", "I'll send Ali notes. Ali's birthday is 5 March"
    remember(one, events=[planned("Met Ali", "Ali", modality="happened")],
             wishes=[{"person": "Ali", "item": "tea", "source_span": "Ali wants tea"}])
    remember(two, commitments=[promise("I'll send Ali notes", "send notes", "Ali")],
             important_dates=[birthday("Ali's birthday is 5 March", "Ali", "5 March")])
    original = rows(db, Person)[0].id
    move = client.get(f"/people/{original}").json()["mentions"]
    second_entry = max(m["entry_id"] for m in move)
    body = {"mention_ids": [m["id"] for m in move if m["entry_id"] == second_entry], "display_name": "Ali",
            "disambiguator": "cousin"}
    created = client.post(f"/people/{original}/split", json=body).json()

    old, new = client.get(f"/people/{original}").json(), client.get(f"/people/{created['id']}").json()
    sections = ("recent_interactions", "wishes", "open_commitments", "important_dates")
    assert [len(old[name]) for name in sections] == [1, 1, 0, 0]
    assert [len(new[name]) for name in sections] == [0, 0, 1, 1]


def test_split_needs_a_label_and_something_left(client, remember):
    for text in ("Met Ali", "Saw Ali"):
        remember(text, events=[planned(text, "Ali", modality="happened")])
    person = client.get("/people").json()[0]["id"]
    ids = [m["id"] for m in client.get(f"/people/{person}").json()["mentions"]]
    assert client.post(f"/people/{person}/split", json={"mention_ids": ids[:1], "display_name": "Ali"}).status_code == 422
    body = {"mention_ids": ids, "display_name": "Ali", "disambiguator": "cousin"}
    assert client.post(f"/people/{person}/split", json=body).status_code == 422


def test_person_edit_can_register_an_initial(client, db, remember):
    remember("Met Hamza", events=[planned("Met Hamza", "Hamza", modality="happened")])
    person = client.get("/people").json()[0]["id"]
    edited = client.patch(f"/people/{person}", json={"relation": "cousin", "add_aliases": ["H"]}).json()
    assert edited["relation"] == "cousin" and "h" in edited["aliases"]


# ---------- Deletion and privacy (R9) ----------


def test_deleting_an_entry_offers_its_event_for_deletion(client, db, google, remember, meeting):
    approve(client, only_suggestion(client)["id"])
    assert client.delete(f"/entries/{meeting['entry_id']}").status_code == 204
    assert current_rows(db, Event) == [] and rows(db, Person) == []
    offer = only_suggestion(client)
    assert (offer["action"], offer["entry_id"], len(google.events)) == ("delete", None, 1)
    approve(client, offer["id"])
    assert google.events == {}
    assert client.get("/suggestions").json()[0]["title"] == "Deleted event"


def test_deleting_an_entry_removes_its_proposals(client, db, remember, promises):
    text = "Sent Ali the ML notes"
    update = {"description": "sent the ML notes", "refers_to": "commitment", "source_span": text}
    entry = remember(text, status_updates=[update])
    assert len(rows(db, PendingCorrection)) == 1
    client.delete(f"/entries/{entry['id']}")
    assert rows(db, PendingCorrection) == []
    assert text not in json.dumps([[a.before, a.after] for a in rows(db, AuditLog)])


def test_export_has_the_users_data_and_no_vectors(client, meeting):
    data = client.get("/export").json()
    assert [e["description"] for e in data["events"]] == ["project meeting"]
    assert data["entries"] and "embedding" not in data["entries"][0] and data["event_people"]


def test_export_holds_only_this_users_data(client, db, meeting):
    import uuid

    from app.models import User

    stranger = User(id=uuid.uuid4(), name="Stranger")
    db.add(stranger)
    db.flush()
    db.add(Entry(user_id=stranger.id, kind="text", raw_text="not yours", recorded_at=dt.datetime(2026, 11, 1)))
    db.commit()
    assert "not yours" not in client.get("/export").text


def test_delete_everything(client, db, google, meeting, two_birthdays):
    meeting_row = next(s for s in client.get("/suggestions").json() if s["source_fact_type"] == "event")
    approve(client, meeting_row["id"])
    assert client.delete("/me/data").status_code == 204
    for model in (Entry, Person, Conflict, Mention, Event, PendingCorrection):
        assert db.scalar(select(func.count(model.id))) == 0
    offer = only_suggestion(client)
    assert (offer["action"], offer["title"]) == ("delete", "Calendar event created by Recall")
    assert google.writes == ["insert"]
    assert [a.action for a in rows(db, AuditLog)] == ["data.deleted"]


def test_split_takes_back_a_relation_that_came_with_the_merge(client, db, remember):
    """Found live on 24 Nov: after merge then split, the gym Ali was still labelled "cousin"."""
    remember("Met Ali at the gym", events=[planned("Met Ali at the gym", "Ali", modality="happened")])
    remember("My cousin Aly called", mentions=[{"surface_text": "Aly", "relation_hint": "cousin", "source_span": "Aly"}],
             events=[planned("My cousin Aly called", "Aly", modality="happened")])
    people = {p.display_name: p for p in rows(db, Person)}
    assert (people["Ali"].relation, people["Aly"].relation) == (None, "cousin")
    kept = people["Ali"].id
    assert client.post(f"/people/{kept}/merge", json={"other_id": people["Aly"].id}).json()["relation"] == "cousin"
    cousin = [m["id"] for m in client.get(f"/people/{kept}").json()["mentions"] if m["surface_text"] == "Aly"]
    created = client.post(f"/people/{kept}/split", json={"mention_ids": cousin, "display_name": "Aly"}).json()
    assert created["relation"] == "cousin"
    assert client.get(f"/people/{kept}").json()["relation"] is None


def test_split_keeps_a_relation_the_staying_mentions_support(client, db, remember):
    for text in ("My cousin Ali came over", "My cousin Ali called"):
        remember(text, mentions=[{"surface_text": "Ali", "relation_hint": "cousin", "source_span": "Ali"}],
                 events=[planned(text, "Ali", modality="happened")])
    person = rows(db, Person)[0].id
    ids = [m["id"] for m in client.get(f"/people/{person}").json()["mentions"]]
    client.post(f"/people/{person}/split", json={"mention_ids": ids[:1], "display_name": "Ali", "disambiguator": "other"})
    assert client.get(f"/people/{person}").json()["relation"] == "cousin"


@pytest.mark.parametrize("said", ["Returned Sara's book today", "kitaab wapas kar di Sara ko", "gave Sara her book back"])
def test_done_matching_understands_other_wordings(db, remember, promises, said):
    _, book = promises
    update = {"description": said, "refers_to": "commitment", "source_span": said}
    remember(said, status_updates=[update])
    assert [(p.fact_id, p.new_value) for p in rows(db, PendingCorrection)] == [(book["id"], "done")]
