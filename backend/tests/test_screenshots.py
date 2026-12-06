"""P5: the screenshot pipeline (SPEC 6.8)."""

import datetime as dt
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import CalendarSuggestion, Event, ScreenshotItem
from app.services import dates, embed, ocr, vision
from app.services.facts import current

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
UPLOADED = "2026-11-20T12:00:00"


@pytest.fixture
def upload(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)
    monkeypatch.setattr(
        embed, "get_embedder", lambda: SimpleNamespace(embed_document=lambda *args: None, embed_query=lambda *args: None)
    )

    def run(data=PNG, expect=201, **fields):
        read = vision.Screenshot(
            **{
                "category": "event_poster", "title": "Qawwali Night", "date_text": "Saturday, 28th November",
                "time_text": "7 - 10 PM", "venue": "PNCA, Islamabad", "other_text": "Tickets 1500", "confidence": 0.9,
                **fields,
            }
        )
        reading = vision.Reading(read, vision.all_text(read), "vlm", vision.VLM_PROMPT)
        monkeypatch.setattr(vision, "read", lambda *args, **kwargs: reading)
        response = client.post(
            "/entries/screenshot", files={"image": ("../evil.exe", data, "text/plain")}, data={"recorded_at": UPLOADED}
        )
        assert response.status_code == expect, response.text
        return response.json()

    return run


@pytest.fixture
def committed(upload, commit):
    return commit(upload())


def test_upload_ends_in_review_with_the_image_beside_the_fields(client, upload):
    entry = upload()
    item = entry["screenshot_items"][0]
    assert (entry["status"], item["status"], entry["events"]) == ("review", "pending", [])
    assert (item["event_date"], item["event_time"]) == ("2026-11-28", "19:00:00")
    assert "Tickets 1500" in entry["raw_text"]
    assert ".." not in entry["image_path"] and entry["image_path"].endswith(".png")

    page = client.get(f"/entries/{entry['id']}/review").json()
    assert page["will_suggest"] == [{"type": "screenshot_item", "id": item["id"]}]
    assert page["date_resolutions"][0]["phrase"] == "Saturday, 28th November"
    assert client.get(page["image_url"]).content == PNG
    assert client.get("/suggestions").json() == []  # only commit suggests


def test_commit_makes_an_event_an_item_and_a_suggestion(client, committed):
    event = committed["events"][0]
    assert (event["status"], event["modality"], event["place"]["name"]) == ("confirmed", "planned", "PNCA, Islamabad")
    assert committed["screenshot_items"][0]["fields"]["event_id"] == event["id"]
    suggestion = client.get("/suggestions").json()[0]
    assert (suggestion["source_fact_type"], suggestion["status"]) == ("event", "suggested")
    assert (suggestion["title"], suggestion["start_date"]) == ("Qawwali Night", "2026-11-28")


@pytest.mark.parametrize("category", ["recipe", "note", "receipt", "contact", "other"])
def test_a_recipe_note_or_other_creates_no_suggestion(client, upload, commit, category):
    entry = commit(upload(category=category, title="Chicken Karahi", date_text="28 November", venue=None))
    assert entry["events"] == [] and entry["screenshot_items"][0]["event_date"] is None
    assert client.get("/suggestions").json() == []


def test_an_unclear_date_is_never_suggested(client, upload, commit):
    entry = commit(upload(date_text="coming soon"))
    assert entry["events"][0]["date_resolved"] is False
    assert client.get("/suggestions").json() == []


def test_the_review_edit_is_what_becomes_the_event(client, upload, commit):
    entry = upload()
    change = {"title": "Sufi Night", "event_date": "2026-11-29"}
    edit = {"type": "screenshot_item", "id": entry["screenshot_items"][0]["id"], "changes": change}
    event = commit(entry, edits=[edit])["events"][0]
    assert (event["description"], event["event_date"]) == ("Sufi Night", "2026-11-29")


def test_a_category_corrected_at_review_decides(client, upload, commit):
    entry = upload(category="recipe", title="Food Festival")
    edit = {
        "type": "screenshot_item",
        "id": entry["screenshot_items"][0]["id"],
        "changes": {"category": "event_poster", "event_date": "2026-11-28"},
    }
    assert commit(entry, edits=[edit])["events"]
    assert len(client.get("/suggestions").json()) == 1


def test_rejecting_the_screenshot_creates_nothing(client, upload, commit):
    entry = upload()
    commit(entry, rejected=[{"type": "screenshot_item", "id": entry["screenshot_items"][0]["id"]}])
    assert client.get("/suggestions").json() == []


def current_one(db, model):
    db.expire_all()
    return db.scalars(select(model).where(current(model))).one()


def test_editing_the_item_updates_its_event_and_suggestion(client, db, committed):
    change = {"event_date": "2026-11-29", "venue": "Lok Virsa"}
    assert client.patch(f"/facts/screenshot_item/{committed['screenshot_items'][0]['id']}", json=change).status_code == 200
    event = current_one(db, Event)
    assert (event.event_date, event.place.name) == (dt.date(2026, 11, 29), "Lok Virsa")
    assert [current_one(db, model).version for model in (ScreenshotItem, Event)] == [2, 2]  # one edit, one version each
    offered = db.scalars(select(CalendarSuggestion).where(CalendarSuggestion.status == "suggested")).one()
    assert offered.start_date == dt.date(2026, 11, 29)


def test_editing_the_event_updates_the_item(client, db, committed):
    client.patch(f"/facts/event/{committed['events'][0]['id']}", json={"event_date": "2026-12-01"})
    item = current_one(db, ScreenshotItem)
    assert (item.event_date, item.venue) == (dt.date(2026, 12, 1), "PNCA, Islamabad")


def test_making_it_a_recipe_retires_the_event(client, db, committed):
    client.patch(f"/facts/screenshot_item/{committed['screenshot_items'][0]['id']}", json={"category": "recipe"})
    db.expire_all()
    assert db.scalars(select(Event).where(current(Event))).all() == []
    assert client.get("/suggestions", params={"status": "suggested"}).json() == []


@pytest.mark.parametrize("data, status", [(b"", 400), (b"<svg></svg>", 415), (b"GIF89a....", 415)])
def test_bad_uploads_are_refused(upload, data, status):
    upload(data=data, expect=status)


def test_a_failed_reading_keeps_the_image(client, monkeypatch, tmp_path):
    def down(*args, **kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)
    monkeypatch.setattr(vision, "read", down)
    entry = client.post("/entries/screenshot", files={"image": ("a.png", PNG)}).json()
    assert entry["status"] == "failed"
    assert (tmp_path / entry["image_path"]).read_bytes() == PNG


def test_the_flag_selects_the_ocr_baseline(monkeypatch, tmp_path):
    found = vision.Screenshot(
        category="note", title=None, date_text=None, time_text=None, venue=None, other_text="", confidence=0.5
    )
    used = []
    monkeypatch.setattr(get_settings(), "screenshot_engine", "ocr")
    monkeypatch.setattr(ocr, "read_text", lambda path: "milk, eggs")
    monkeypatch.setattr(vision.llm, "structured", lambda kind, *args: used.append(kind) or found)
    reading = vision.read(tmp_path / "note.png")
    assert (used, reading.text, reading.prompt_version) == (["screenshot.ocr"], "milk, eggs", vision.OCR_PROMPT)


@pytest.mark.parametrize(
    "data, suffix",
    [(PNG, ".png"), (b"\xff\xd8\xff\xe0", ".jpg"), (b"RIFF0000WEBPVP8 ", ".webp")],
)
def test_image_type(data, suffix):
    assert vision.image_type(data)[0] == suffix


@pytest.mark.parametrize(
    "printed, expected",
    [
        ("Saturday, 28th November 2026", "2026-11-28"),
        ("SAT 28 NOV", "2026-11-28"),
        ("Sat, Nov 28, 2026", "2026-11-28"),
        ("28.11.2026", "2026-11-28"),
        ("28/11/2026", "2026-11-28"),
        ("28–30 November 2026", "2026-11-28"),
        ("Nov 28-30, 2026", "2026-11-28"),
        ("28 November - 2 December 2026", "2026-11-28"),
        ("November 28, 2026", "2026-11-28"),
        ("5 Jan", "2027-01-05"),
        ("2026-12-05", "2026-12-05"),
        ("coming soon", None),
    ],
)
def test_printed_dates(printed, expected):
    found = dates.resolve_printed(printed, dt.datetime.fromisoformat(UPLOADED)).date
    assert found == (dt.date.fromisoformat(expected) if expected else None)


@pytest.mark.parametrize(
    "printed, expected",
    [
        ("7:00 PM", "19:00"), ("7 - 10 PM", "19:00"), ("11 - 2 pm", "11:00"), ("10:30-12 pm", "10:30"),
        ("7:30 PM – 10:00 PM", "19:30"), ("1900 hrs", "19:00"), ("19:45", "19:45"), ("evening", None),
    ],
)
def test_printed_times(printed, expected):
    assert dates.resolve_printed_time(printed) == (dt.time.fromisoformat(expected) if expected else None)


def test_an_appointment_is_suggested_like_an_event(client, upload, commit):
    entry = commit(upload(category="appointment", title="Dentist, Dr Imran", date_text="28 November", venue="F-8 Clinic"))
    assert entry["events"] and client.get("/suggestions").json()[0]["start_date"] == "2026-11-28"
