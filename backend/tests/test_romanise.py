"""D96: Urdu or Hindi script is transliterated to Roman Urdu, checked by code, before extraction."""

import json

import pytest
from sqlalchemy import select

from app.models import AuditLog, Event
from app.services import ingest, romanise
from tests.test_pipeline import EMPTY, event, scripted  # noqa: F401  (scripted is a fixture)

URDU = "میں کل حمزہ سے ملا اور ۸ بجے کھانا کھایا"
ROMAN = "Main kal Hamza se mila aur 8 baje khana khaya"
HINDI = "मैं कल हमज़ा से मिला"


@pytest.fixture
def model(monkeypatch):
    """The transliteration model's answer, and how often it was asked."""
    calls = []

    def answer(text: str):
        def structured(kind, version, contents, schema, entry_id=None):
            calls.append((kind, version))
            return schema(text=text)

        monkeypatch.setattr(romanise.llm, "structured", structured)
        return calls

    return answer


@pytest.mark.parametrize(
    ("text", "expected"),
    [(URDU, True), (HINDI, True), (ROMAN, False), ("I met Ali on Monday", False), ("", False),
     ("Met Hamza at the library, بہت اچھا لگا", True),  # a phrase in Urdu script is enough
     ("Met Hamza 🙂 at 5", False)],
)
def test_only_urdu_or_hindi_script_entries_are_transliterated(text, expected):
    assert romanise.needs_romanising(text) is expected


def test_numbers_are_read_in_every_script():
    assert romanise.numbers("۸ بجے، ٣ دن، ५ लोग, 10 pm") == ["8", "3", "5", "10"]


@pytest.mark.parametrize(
    "written",
    ["", "میں کل Hamza se mila aur 8 baje khana khaya", "Main kal Hamza se mila aur baje khana khaya", "Main"],
    ids=["empty", "script left", "number dropped", "too short"],
)
def test_a_transliteration_that_fails_a_check_is_not_used(model, written):
    calls = model(written)
    assert romanise.romanise(URDU) == URDU
    assert calls == [("romanise", "romanise_v1")]


def test_a_good_transliteration_is_used(model):
    model(ROMAN)
    assert romanise.romanise(URDU) == ROMAN


def test_roman_urdu_and_english_never_reach_the_model(model):
    calls = model("unused")
    assert romanise.romanise(ROMAN) == ROMAN
    assert calls == []


def test_an_urdu_script_entry_is_extracted_from_roman_urdu(db, make_entry, scripted, model):
    model(ROMAN)
    prompts = scripted(json.dumps({**EMPTY, "events": [event("kal Hamza se mila", ["Hamza"])]}))
    entry = make_entry(URDU, status="processing")
    ingest.process_entry(db, entry)

    assert entry.status == "review"
    assert entry.raw_text == ROMAN
    assert db.scalar(select(Event.source_span)) == "kal Hamza se mila"  # the span check ran on Roman Urdu
    assert json.dumps(ROMAN) in prompts[0]
    romanised = db.scalar(select(AuditLog).where(AuditLog.action == "entry.romanised"))
    assert romanised.before == {"raw_text": URDU}  # the original is kept


def test_a_rejected_transliteration_keeps_the_original_text(db, make_entry, scripted, model):
    model("")
    scripted("not json", "still not json")
    entry = make_entry(URDU, status="processing")
    ingest.process_entry(db, entry)

    assert entry.status == "failed"
    assert entry.raw_text == URDU
    assert db.scalar(select(AuditLog).where(AuditLog.action == "entry.romanised")) is None


def test_a_failed_urdu_entry_succeeds_on_retry(client, db, make_entry, scripted, model):
    scripted(json.dumps({**EMPTY, "events": [event("kal Hamza se mila", ["Hamza"])]}))
    model(ROMAN)
    entry = make_entry(URDU, status="failed")
    assert client.post(f"/entries/{entry.id}/retry").json()["status"] == "review"
    db.refresh(entry)
    assert entry.raw_text == ROMAN
