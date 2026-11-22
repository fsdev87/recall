"""The daily quota: the app falls back, and evaluation (fallback off) stops."""

from types import SimpleNamespace

import pytest
from google.genai import types

from app.config import get_settings
from app.services import calls, intent, llm, retry

PRIMARY, FALLBACK = "primary-model", "fallback-model"


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_fallback_model", FALLBACK)
    monkeypatch.setattr(llm, "_exhausted_until", {})
    seen, spent = [], set()

    def generate(stats, contents, config):
        seen.append(stats.model)
        if stats.model in spent:
            raise retry.QuotaExhausted("gone")
        return "answer"

    monkeypatch.setattr(llm, "_generate", generate)
    return SimpleNamespace(seen=seen, spent=spent)


def ask():
    stats = calls.CallStats(PRIMARY)
    return llm.generate(stats, "hi", types.GenerateContentConfig()), stats.model


def test_the_primary_model_is_used_while_it_has_quota(provider):
    assert ask() == ("answer", PRIMARY)


def test_an_exhausted_daily_quota_falls_back_and_is_not_retried_every_call(provider):
    provider.spent.add(PRIMARY)
    assert ask() == ("answer", FALLBACK)
    assert ask() == ("answer", FALLBACK)
    assert provider.seen == [PRIMARY, FALLBACK, FALLBACK]


def test_without_a_fallback_it_stops(provider, monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_fallback_model", "")
    provider.spent.add(PRIMARY)
    with pytest.raises(retry.QuotaExhausted):
        ask()


def test_the_call_log_names_the_model_that_answered(logged_calls):
    with calls.record_call("extract", model=PRIMARY) as stats:
        stats.model = FALLBACK
    assert [row.model for row in logged_calls] == [FALLBACK]


def test_the_classifier_does_not_hide_an_exhausted_quota(monkeypatch):
    def gone(*args):
        raise retry.QuotaExhausted("gone")

    monkeypatch.setattr(intent.llm, "structured", gone)
    with pytest.raises(retry.QuotaExhausted):
        intent.classify("I sent the notes")
