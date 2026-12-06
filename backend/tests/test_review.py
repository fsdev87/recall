"""P2 through the API: capture -> review -> commit, and entry editing (SPEC 6.5, 6.7)."""

import pytest
from sqlalchemy import func, select

from app.models import CalendarSuggestion, EntryRevision, Event, Person, UserAnchor, Wish
from app.schemas import Extraction
from app.services import extract, revision
from app.services.facts import current


def mention(name, relation=None, span=None):
    return {"surface_text": name, "relation_hint": relation, "source_span": span or name}


def met(span, *people, **extra):
    base = {"description": "met", "event_type": "meeting", "modality": "happened", "source_span": span}
    return {**base, "people": list(people), **extra}


def wants(person, item, span):
    return {"person": person, "item": item, "source_span": span}


def names(db):
    return sorted((p.display_name, p.disambiguator) for p in db.scalars(select(Person)))


def confirmed_events(db):
    return db.scalars(select(Event).where(current(Event)).order_by(Event.id)).all()


@pytest.fixture
def hamza_bhai(capture, commit):
    text = "Met Hamza bhai yesterday"
    entry = capture(text, mentions=[mention("Hamza bhai")], events=[met(text, "Hamza bhai", date_phrase="yesterday")])
    return commit(entry)


def test_confirm_all_creates_people_and_confirms(db, hamza_bhai):
    assert hamza_bhai["status"] == "committed"
    assert names(db) == [("Hamza bhai", None)]
    event = hamza_bhai["events"][0]
    assert (event["status"], event["event_date"]) == ("confirmed", "2026-11-17")
    assert [p["display_name"] for p in event["people"]] == ["Hamza bhai"]
    assert hamza_bhai["mentions"][0]["resolution"] == "new_person"


def test_nothing_is_confirmed_before_commit(db, capture):
    capture("Met Ali", mentions=[mention("Ali")], events=[met("Met Ali", "Ali")])
    assert confirmed_events(db) == [] and names(db) == []


def test_review_shows_text_dates_and_what_will_be_suggested(client, capture):
    text = "Lunch with Ali on Friday. I might see Sara someday"
    entry = capture(
        text,
        events=[
            met("Lunch with Ali on Friday", "Ali", modality="planned", date_phrase="Friday"),
            met("I might see Sara someday", "Sara", modality="planned", date_phrase="someday"),
        ],
    )
    page = client.get(f"/entries/{entry['id']}/review").json()
    lunch, maybe = page["entry"]["events"]
    assert page["entry"]["raw_text"] == text
    assert [(d["date"], d["resolved"]) for d in page["date_resolutions"]] == [("2026-11-20", True), (None, False)]
    assert maybe["modality"] == "tentative"
    assert page["will_suggest"] == [{"type": "event", "id": lunch["id"]}]
    assert page["diff"] is None and page["audio_url"] is None


def test_an_ambiguous_name_blocks_confirm_all(client, db, capture, commit, hamza_bhai):
    entry = capture(
        "My cousin Hamza came over",
        mentions=[mention("Hamza", "cousin")],
        events=[met("My cousin Hamza came over", "Hamza")],
    )
    shown = client.get(f"/entries/{entry['id']}/review").json()["mentions"][0]
    assert shown["resolution"] == "unresolved"
    card = shown["candidates"]["people"][0]
    assert (card["last_seen"], card["snippet"]) == ("2026-11-17", "Met Hamza bhai yesterday")

    refusal = commit(entry, expect=422)
    assert "Hamza" in refusal["detail"]
    assert client.get(f"/entries/{entry['id']}").json()["status"] == "review"


def test_the_user_separates_two_hamzas(db, capture, commit, hamza_bhai):
    entry = capture(
        "My cousin Hamza came over",
        mentions=[mention("Hamza", "cousin")],
        events=[met("My cousin Hamza came over", "Hamza")],
    )
    decision = {"mention_id": entry["mentions"][0]["id"], "action": "new", "disambiguator": "cousin"}
    commit(entry, mention_decisions=[decision])
    assert names(db) == [("Hamza", "cousin"), ("Hamza bhai", None)]
    assert [p.disambiguator for p in confirmed_events(db)[1].people] == ["cousin"]


def test_a_second_person_with_the_same_name_needs_a_label(capture, commit, hamza_bhai):
    entry = capture("Met Hamza", mentions=[mention("Hamza")], events=[met("Met Hamza", "Hamza")])
    decision = {"mention_id": entry["mentions"][0]["id"], "action": "new"}
    assert "label" in commit(entry, expect=422, mention_decisions=[decision])["detail"]


def test_linking_to_an_existing_person(db, capture, commit, hamza_bhai):
    entry = capture("Met Hamzee", mentions=[mention("Hamzee")], events=[met("Met Hamzee", "Hamzee")])
    person = db.scalar(select(Person.id))
    commit(entry, mention_decisions=[{"mention_id": entry["mentions"][0]["id"], "action": "link", "person_id": person}])
    assert len(names(db)) == 1
    assert [e.people[0].id for e in confirmed_events(db)] == [person, person]


def test_names_are_resolved_again_at_commit(db, capture, commit):
    first = capture("Met Ali", mentions=[mention("Ali")], events=[met("Met Ali", "Ali")])
    second = capture("Saw Ali", mentions=[mention("Ali")], events=[met("Saw Ali", "Ali")])
    commit(first)
    commit(second)  # "new person" when captured, known by now
    assert names(db) == [("Ali", None)]


def test_two_same_name_people_in_one_entry(db, capture, commit):
    text = "Hamza from uni met my cousin Hamza"
    entry = capture(
        text,
        mentions=[mention("Hamza", "uni", "Hamza from uni"), mention("Hamza", "cousin", "my cousin Hamza")],
        events=[met(text, "Hamza")],
        wishes=[wants("Hamza", "a bike", "cousin Hamza")],
    )
    uni, cousin = entry["mentions"]
    both = [{"mention_id": m["id"], "action": "new"} for m in (uni, cousin)]
    assert "Choose which" in commit(entry, expect=422, mention_decisions=both)["detail"]

    event = {"type": "event", "id": entry["events"][0]["id"]}
    wish = {"type": "wish", "id": entry["wishes"][0]["id"]}
    commit(
        entry,
        mention_decisions=[
            {"mention_id": uni["id"], "action": "new", "disambiguator": "uni", "facts": [event]},
            {"mention_id": cousin["id"], "action": "new", "disambiguator": "cousin", "facts": [event, wish]},
        ],
    )
    assert sorted(p.disambiguator for p in confirmed_events(db)[0].people) == ["cousin", "uni"]
    assert db.scalar(select(Wish).where(current(Wish))).person.disambiguator == "cousin"


def test_edit_at_review_keeps_what_was_extracted(db, capture, commit):
    entry = capture("Met Ali", events=[met("Met Ali", "Ali")])
    change = {"type": "event", "id": entry["events"][0]["id"], "changes": {"event_date": "2026-11-16"}}
    old, new = commit(entry, edits=[change])["events"]
    assert (old["status"], old["event_date"]) == ("superseded", None)
    assert (new["status"], new["event_date"], new["version"], new["change_reason"]) == (
        "confirmed", "2026-11-16", 2, "user_edit",
    )
    assert new["supersedes_id"] == old["id"]
    assert [p["display_name"] for p in new["people"]] == ["Ali"]


def test_rejected_facts_never_become_memory_or_people(db, capture, commit):
    entry = capture("Met Ali", mentions=[mention("Ali")], events=[met("Met Ali", "Ali")])
    commit(entry, rejected=[{"type": "event", "id": entry["events"][0]["id"]}])
    assert confirmed_events(db) == [] and names(db) == []


@pytest.mark.parametrize(
    "changes",
    [{"month": 2, "day": 30}, {"month": 13}, {"month": None}, {"status": "confirmed"}],
)
def test_invalid_edits_are_refused(capture, commit, changes):
    text = "Sara's birthday is 5 March"
    date = {"person": "Sara", "kind": "birthday", "date_phrase": "5 March", "source_span": text}
    entry = capture(text, important_dates=[date])
    commit(entry, expect=422, edits=[{"type": "important_date", "id": entry["important_dates"][0]["id"], "changes": changes}])


def test_an_incomplete_important_date_must_be_fixed_or_rejected(capture, commit):
    text = "Sara's birthday is in March"
    date = {"person": "Sara", "kind": "birthday", "date_phrase": "March", "source_span": text}
    entry = capture(text, important_dates=[date])
    assert "month and a day" in commit(entry, expect=422)["detail"]
    commit(entry, rejected=[{"type": "important_date", "id": entry["important_dates"][0]["id"]}])


def test_a_fact_of_another_entry_cannot_be_committed_here(capture, commit, hamza_bhai):
    entry = capture("Nothing much")
    commit(entry, expect=422, rejected=[{"type": "event", "id": hamza_bhai["events"][0]["id"]}])


def test_commit_works_once(commit, hamza_bhai):
    commit(hamza_bhai, expect=409)


def test_a_failed_commit_changes_nothing(db, capture, commit):
    text = "Met Ali. Someone wants tea"
    entry = capture(text, events=[met("Met Ali", "Ali")], wishes=[wants("Someone", "tea", "Someone wants tea")])
    assert "who wants" in commit(entry, expect=422)["detail"]
    assert confirmed_events(db) == [] and names(db) == []


def test_capture_and_commit_never_reach_the_calendar(db, capture, commit, monkeypatch):
    from app.services import calendar

    monkeypatch.setattr(calendar, "_service", lambda: pytest.fail("R3: no calendar write"))
    commit(capture("Lunch on Friday", events=[met("Lunch on Friday", modality="planned", date_phrase="Friday")]))
    assert db.scalar(select(func.count(CalendarSuggestion.id)).where(CalendarSuggestion.status == "created")) == 0


# ---------- Editing an entry ----------


def edit(client, scripted_extraction, entry, text, **extraction):
    scripted_extraction[text] = extraction
    response = client.patch(f"/entries/{entry['id']}", json={"raw_text": text})
    assert response.status_code == 200, response.text
    return client.get(f"/entries/{entry['id']}/review").json()


@pytest.fixture
def two_facts(capture, commit):
    text = "Met Ali yesterday. Sara wants a kite"
    entry = capture(
        text,
        events=[met("Met Ali yesterday", "Ali", date_phrase="yesterday")],
        wishes=[wants("Sara", "a kite", "Sara wants a kite")],
    )
    return commit(entry)


def test_edit_shows_added_changed_and_removed(client, db, scripted_extraction, commit, two_facts):
    text = "Met Ali on Monday. Bilal wants socks"
    page = edit(
        client, scripted_extraction, two_facts, text,
        events=[met("Met Ali on Monday", "Ali", date_phrase="Monday")],
        wishes=[wants("Bilal", "socks", "Bilal wants socks")],
    )
    assert page["entry"]["status"] == "review"
    assert db.scalar(select(EntryRevision.raw_text)) == two_facts["raw_text"]
    diff = page["diff"]
    assert [f["type"] for f in diff["changed"]] == ["event"]
    assert [f["type"] for f in diff["added"]] == ["wish"]
    assert diff["removed"] == [{"type": "wish", "id": two_facts["wishes"][0]["id"]}]
    assert confirmed_events(db)[0].event_date.isoformat() == "2026-11-17"  # old values until commit (R2)

    commit(page["entry"])
    events = confirmed_events(db)
    assert [(e.event_date.isoformat(), e.version, e.change_reason) for e in events] == [("2026-11-16", 2, "entry_edit")]
    assert list(db.scalars(select(Wish.item).where(current(Wish)))) == ["socks"]


def test_a_removed_fact_can_be_kept(client, db, scripted_extraction, commit, two_facts):
    page = edit(client, scripted_extraction, two_facts, "Met Ali yesterday",
                events=[met("Met Ali yesterday", "Ali", date_phrase="yesterday")])
    commit(page["entry"], keep=page["diff"]["removed"])
    assert list(db.scalars(select(Wish.item).where(current(Wish)))) == ["a kite"]


def test_an_unchanged_fact_keeps_its_row(client, db, scripted_extraction, commit, two_facts):
    page = edit(
        client, scripted_extraction, two_facts, two_facts["raw_text"] + ".",
        events=[met("Met Ali yesterday", "Ali", date_phrase="yesterday")],
        wishes=[wants("Sara", "a kite", "Sara wants a kite")],
    )
    assert page["diff"] == {"added": [], "changed": [], "removed": []}
    commit(page["entry"])
    assert [e.id for e in confirmed_events(db)] == [two_facts["events"][0]["id"]]


def test_a_failed_re_extraction_changes_nothing(client, monkeypatch, two_facts):
    def down(*args, **kwargs):
        raise extract.InvalidExtraction(["bad"])

    monkeypatch.setattr(revision.extract, "extract", down)
    assert client.patch(f"/entries/{two_facts['id']}", json={"raw_text": "new"}).status_code == 502
    after = client.get(f"/entries/{two_facts['id']}").json()
    assert (after["raw_text"], after["status"]) == (two_facts["raw_text"], "committed")


def test_setting_an_anchor_updates_what_is_waiting(client, db, user_id, capture):
    db.add(UserAnchor(user_id=user_id, name="Eid", aliases=[], date=None))
    db.commit()
    entry = capture("Dinner after Eid", events=[met("Dinner after Eid", modality="planned", date_phrase="after Eid")])
    assert entry["events"][0]["date_resolved"] is False
    anchor = client.get("/anchors").json()[0]
    assert client.put(f"/anchors/{anchor['id']}", json={"date": "2026-11-25"}).status_code == 200
    assert client.get(f"/entries/{entry['id']}").json()["events"][0]["event_date"] == "2026-11-26"


@pytest.mark.parametrize("shot", extract.examples(), ids=lambda shot: shot["text"][:25])
def test_few_shot_examples_obey_the_schema(shot):
    assert Extraction.model_validate(shot["output"], context={"raw_text": shot["text"]})


def test_the_baseline_prompt_has_no_examples():
    zero, few = extract.system_prompt(extract.ZERO_SHOT_VERSION), extract.system_prompt()
    assert few.startswith(zero) and len(extract.examples()) >= 3 and "Examples (invented" not in zero


def test_identity_hint_is_checked_and_never_links(client, db, capture, commit, hamza_bhai, monkeypatch):
    from app.services import identity_hint, llm

    entry = capture("My cousin Hamza came over", mentions=[mention("Hamza", "cousin")],
                    events=[met("My cousin Hamza came over", "Hamza")])
    shown = client.get(f"/entries/{entry['id']}/review").json()["mentions"][0]
    person_id = shown["candidates"]["people"][0]["person_id"]
    url = f"/entries/{entry['id']}/mentions/{shown['id']}/hint"

    def answer(pid, evidence):
        monkeypatch.setattr(llm, "structured", lambda *a, **k: identity_hint.Hint(
            person_id=pid, evidence=evidence, reason="Same wording as before."))

    answer(person_id, "my cousin Hamza")  # copied from the entry
    good = client.post(url).json()
    assert good["status"] == "suggested" and good["person_id"] == person_id
    answer(person_id, "they are best friends")  # not in anything the model was shown
    assert client.post(url).json()["status"] == "no_clue"
    answer(999, "my cousin Hamza")  # not a candidate
    assert client.post(url).json()["status"] == "no_clue"
    assert client.get(f"/entries/{entry['id']}/review").json()["mentions"][0]["resolution"] == "unresolved"
