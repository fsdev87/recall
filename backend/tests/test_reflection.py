"""F7 weekly reflection (D90) and F6 reminder notifications."""

import datetime as dt

import pytest

from app import models
from app.config import get_settings
from app.services import llm, notifications, reflection
from app.services.reflection import Sentence

WEEK = dt.date(2026, 11, 16)  # a Monday


@pytest.fixture
def week(db, user_id, make_entry, make_person):
    hamza = make_person("Hamza")
    sara = make_person("Sara")
    entry = make_entry("Coffee with Hamza at Cafe Aylanto on Wednesday. Promised Sara the notes by Friday.",
                       recorded="2026-11-18T20:00:00")
    gym = make_entry("Gym with Hamza", recorded="2026-11-20T20:00:00")
    coffee = models.Event(user_id=user_id, entry_id=entry.id, source_span="Coffee with Hamza", status="confirmed",
                          description="coffee", event_type="meeting", event_date=dt.date(2026, 11, 18),
                          modality="happened", date_resolved=True)
    coffee.people.append(hamza)
    gym_event = models.Event(user_id=user_id, entry_id=gym.id, source_span="Gym with Hamza", status="confirmed",
                             description="gym session", event_type="meeting", event_date=dt.date(2026, 11, 20),
                             modality="happened", date_resolved=True)
    gym_event.people.append(hamza)
    notes = models.Commitment(user_id=user_id, entry_id=entry.id, source_span="Promised Sara the notes",
                              status="confirmed", description="send Sara the notes", direction="i_owe",
                              counterpart_person_id=sara.id, due_date=dt.date(2026, 11, 20), state="open")
    plan = models.Event(user_id=user_id, entry_id=entry.id, source_span="maybe dinner", status="confirmed",
                        description="dinner with Sara", event_type="meeting", event_date=dt.date(2026, 11, 25),
                        modality="tentative", date_resolved=True)
    birthday = models.ImportantDate(user_id=user_id, entry_id=entry.id, source_span="Sara's birthday",
                                    status="confirmed", person_id=sara.id, kind="birthday", month=11, day=28)
    pending = models.Event(user_id=user_id, entry_id=entry.id, source_span="x", status="pending",
                           description="unconfirmed thing", event_type="other", event_date=dt.date(2026, 11, 19),
                           modality="happened")
    db.add_all([coffee, gym_event, notes, plan, birthday, pending])
    db.commit()
    return {"coffee": coffee, "notes": notes}


def test_collect_uses_confirmed_facts_and_code_counts(db, user_id, week):
    data = reflection.collect(db, user_id, WEEK)
    sections = {item.section for item in data.items}
    assert sections == {"met", "promises_made", "due", "coming_up", "dates"}
    assert all("unconfirmed" not in item.text() for item in data.items)  # pending facts never appear
    assert data.stats["meetings"] == 2 and data.stats["entries_recorded"] == 2
    tentative = next(i for i in data.items if i.section == "coming_up")
    assert "tentative" in tentative.template and tentative.data["on"] == "Wed 25 Nov"
    due = next(i for i in data.items if i.section == "due")
    assert due.data["status"] == "overdue"  # due Fri 20, the week ends Sun 22


def test_template_reflection_cites_every_fact(db, user_id, week):
    content = reflection.write(reflection.collect(db, user_id, WEEK), use_model=False)
    cited = {ref for section in content["sections"] for s in section["sentences"] for ref in s["refs"]}
    assert cited == {fact["ref"] for fact in content["facts"]}
    assert content["generator"] == "template"
    assert content["summary"].startswith("You recorded 2 entries")


def test_checks_reject_invented_numbers_inferences_and_wrong_refs(db, user_id, week):
    items = {i.ref: i for i in reflection.collect(db, user_id, WEEK).items}
    met = [r for r, i in items.items() if i.section == "met"]
    ok = Sentence(text="You had coffee with Hamza on Wed 18 Nov.", refs=[met[0]])
    assert reflection.check(ok, items, "met") is None
    assert "number" in reflection.check(Sentence(text="You met Hamza 5 times.", refs=met), items, "met")
    assert "inference" in reflection.check(Sentence(text="You and Hamza seem close.", refs=met), items, "met")
    assert "inference" in reflection.check(Sentence(text="A happy coffee with Hamza.", refs=met), items, "met")
    assert reflection.check(Sentence(text="Coffee with Hamza.", refs=[]), items, "met")
    other = next(r for r, i in items.items() if i.section != "met")
    assert reflection.check(Sentence(text="Coffee.", refs=[other]), items, "met")


def test_model_sections_that_break_rules_fall_back_to_the_template(db, user_id, week, monkeypatch):
    data = reflection.collect(db, user_id, WEEK)
    met = [i.ref for i in data.items if i.section == "met"]
    due = [i.ref for i in data.items if i.section == "due"]

    def fake(kind, version, prompt, schema, entry_id=None):
        assert "DATA only" in prompt and version == "reflect_v1"
        return reflection.Written(sections=[
            reflection.SectionText(key="met", sentences=[
                Sentence(text="You saw Hamza twice: coffee on Wed 18 Nov and the gym on Fri 20 Nov.", refs=met)]),
            reflection.SectionText(key="due", sentences=[
                Sentence(text="You must feel stressed about the notes.", refs=due)]),
        ])

    monkeypatch.setattr(llm, "structured", fake)
    content = reflection.write(data)
    by_key = {s["key"]: s for s in content["sections"]}
    assert content["generator"] == "llm"
    assert by_key["met"]["sentences"][0]["text"].startswith("You saw Hamza twice")
    assert "due" in content["fallback_sections"] and content["rejected_sentences"][0]["section"] == "due"
    assert "stressed" not in str(by_key["due"])
    cited = {ref for s in content["sections"] for x in s["sentences"] for ref in x["refs"]}
    assert cited == {f["ref"] for f in content["facts"]}  # facts the model skipped are added back


def test_model_failure_still_gives_a_reflection(db, user_id, week):
    content = reflection.write(reflection.collect(db, user_id, WEEK))  # Gemini is offline in tests
    assert content["generator"] == "template" and content["sections"]


def test_reflection_routes(client, week, monkeypatch):
    monkeypatch.setattr(reflection.dates, "today", lambda: dt.date(2026, 11, 24))
    built = client.post("/reflections", json={"week_start": "2026-11-18"}).json()
    assert built["week_start"] == "2026-11-16"
    again = client.post("/reflections", json={"week_start": "2026-11-16"}).json()
    assert again["id"] == built["id"]  # one per week, rebuilt in place
    assert [r["id"] for r in client.get("/reflections").json()] == [built["id"]]
    assert client.post("/reflections", json={"week_start": "2026-12-30"}).status_code == 422
    assert client.post(f"/reflections/{built['id']}/email").status_code in (409, 503)
    text = reflection.as_text(built["content"], "https://app.example")
    assert "https://app.example/entries/" in text and "does not guess" in text


def test_notifications_are_stored_once(db, user_id, week, client):
    today = dt.date(2026, 11, 24)
    first = notifications.sync(db, user_id, today)
    kinds = sorted(n.kind for n in first)
    assert kinds == ["birthday", "event_soon", "overdue"]  # the tentative dinner is tomorrow
    again = notifications.sync(db, user_id, today)
    assert [n.id for n in again] == [n.id for n in first]
    later = notifications.sync(db, user_id, dt.date(2026, 11, 26))
    assert sorted(n.kind for n in later) == kinds  # the overdue promise is not stored a second time
    assert client.post(f"/notifications/{first[0].id}/read").status_code == 204
    assert first[0].id not in [n["id"] for n in client.get("/notifications").json()]


def test_jobs_need_the_secret(client, monkeypatch):
    assert client.post("/jobs/reminders").status_code == 403
    monkeypatch.setattr(get_settings(), "jobs_secret", "s3cret-test")
    assert client.post("/jobs/reminders", headers={"X-Jobs-Secret": "wrong"}).status_code == 403
    assert client.post("/jobs/reminders", headers={"X-Jobs-Secret": "s3cret-test"}).status_code == 200
    assert client.post("/jobs/weekly-reflections", headers={"X-Jobs-Secret": "s3cret-test"}).status_code == 200


def test_richer_profile_is_counted_by_code(db, user_id, week, client, monkeypatch):
    from app.services import dates

    monkeypatch.setattr(dates, "today", lambda: dt.date(2026, 11, 24))
    hamza = db.query(models.Person).filter_by(display_name="Hamza").one()
    sara = db.query(models.Person).filter_by(display_name="Sara").one()
    overview = client.get(f"/people/{hamza.id}").json()["overview"]
    assert (overview["times_met"], overview["first_seen"]) == (2, "2026-11-18")
    assert overview["meetings_by_month"][-1] == {"month": "2026-11", "count": 2}
    assert len(overview["meetings_by_month"]) == 6
    sara_view = client.get(f"/people/{sara.id}").json()["overview"]
    assert sara_view["next_important_date"]["date"] == "2026-11-28"
    assert sara_view["next_important_date"]["days_until"] == 4
