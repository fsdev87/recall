import datetime as dt
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.models import Birthday, Promise
from app.schemas import Extraction
from app.services import calendar, extract, ingest, search

EMPTY = {key: [] for key in Extraction.model_fields}
TEXT = "I met Ali on Monday. I'll call Sara by Friday. Sara's birthday is 5 March."


def proposal(**overrides) -> dict:
    return {**EMPTY, **overrides}


@pytest.mark.parametrize(
    "item",
    [
        {"source_span": "I met Bilal", "description": "x", "people": []},
        {"source_span": "i met ali", "description": "x", "people": []},
        {"source_span": "I met Ali", "description": "x", "people": [], "date_phrase": "2026-11-16"},
    ],
)
def test_ungrounded_extraction_is_rejected(item):
    with pytest.raises(ValidationError):
        Extraction.model_validate(proposal(events=[item]), context={"transcript": TEXT})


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
        return prompts

    return script


def test_extraction_retries_once_with_the_error(scripted):
    prompts = scripted("not json", json.dumps(EMPTY))
    assert extract.extract(TEXT) is not None
    assert "failed validation" in prompts[1]


def test_extraction_gives_up_after_one_retry(scripted):
    prompts = scripted("not json", "still not json")
    assert extract.extract(TEXT) is None
    assert len(prompts) == 2


def test_store_facts_resolves_dates_in_code(db, make_entry):
    entry = make_entry(TEXT)
    data = proposal(
        events=[{"source_span": "I met Ali on Monday", "description": "met", "people": ["Ali"], "date_phrase": "Monday"}],
        promises=[
            {"source_span": "I'll call Sara by Friday", "description": "call", "to_person": "Sara", "date_phrase": "by Friday"}
        ],
        birthdays=[{"source_span": "Sara's birthday is 5 March", "person": "Sara", "date_phrase": "5 March"}],
    )
    proposed = Extraction.model_validate(data, context={"transcript": TEXT})
    recorded = dt.datetime(2026, 11, 18, 10)

    assert ingest.store_facts(db, entry, proposed, TEXT, recorded) is True
    db.commit()
    db.refresh(entry)

    assert entry.events[0].event_date == dt.date(2026, 11, 16)
    assert entry.promises[0].due_date == dt.date(2026, 11, 20)
    assert (entry.birthdays[0].month, entry.birthdays[0].day) == (3, 5)


@pytest.mark.parametrize(
    "month, day, start, rule",
    [(3, 5, "2027-03-05", "BYMONTHDAY=5"), (2, 29, "2027-02-28", "BYMONTHDAY=-1")],
)
def test_birthday_event_recurs_yearly(month, day, start, rule):
    fact = Birthday(entry_id=1, source_span="x", month=month, day=day)
    fact.person = ingest.people.Person(canonical_name="Sara")
    event = calendar.build_event(fact, dt.date(2026, 11, 18))
    assert event["start"]["date"] == start
    assert "FREQ=YEARLY" in event["recurrence"][0] and rule in event["recurrence"][0]


def test_promise_event_is_one_all_day_event():
    fact = Promise(entry_id=1, source_span="x", description="call", due_date=dt.date(2026, 11, 30))
    event = calendar.build_event(fact, dt.date(2026, 11, 18))
    assert (event["start"]["date"], event["end"]["date"]) == ("2026-11-30", "2026-12-01")
    assert "recurrence" not in event


def test_full_text_query_does_not_stem_twice(monkeypatch):
    queries = []
    db = SimpleNamespace(scalars=lambda query: queries.append(query) or [])
    monkeypatch.setattr(search, "get_embedder", lambda: SimpleNamespace(embed_query=lambda q: [0.0] * 768))
    search.hybrid_search(db, "user", "university")
    sql = str(queries[1].compile(dialect=postgresql.dialect()))
    assert " to_tsquery(" not in sql
    assert "AS TSQUERY)" in sql


def test_reciprocal_rank_fusion_rewards_agreement():
    assert search.reciprocal_rank_fusion([[1, 2, 3], [2, 4]])[0] == 2
    assert search.reciprocal_rank_fusion([[], []]) == []
