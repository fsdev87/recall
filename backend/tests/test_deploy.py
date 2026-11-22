"""P6: startup, the migrations flag and log masking."""

import logging
import sys

import pytest
from fastapi.testclient import TestClient

from app import logs, start
from app.config import get_settings
from app.main import app


@pytest.mark.parametrize(
    "value, enabled",
    [(None, False), ("", False), ("false", False), ("1", False), ("yes", False), ("true", True), ("TRUE", True)],
)
def test_migrations_need_the_word_true(monkeypatch, value, enabled):
    monkeypatch.delenv("RUN_MIGRATIONS", raising=False)
    if value is not None:
        monkeypatch.setenv("RUN_MIGRATIONS", value)
    assert start.migrations_enabled() is enabled


@pytest.mark.parametrize("flag, runs", [("false", 0), ("true", 1)])
def test_start_migrates_only_when_asked(monkeypatch, flag, runs):
    calls = []
    monkeypatch.setenv("RUN_MIGRATIONS", flag)
    monkeypatch.setattr(start.logs, "configure", lambda: None)
    monkeypatch.setattr(start, "migrate", lambda: calls.append("migrate"))
    monkeypatch.setattr(start.uvicorn, "run", lambda *args, **kwargs: None)
    start.main()
    assert len(calls) == runs


def test_startup_creates_the_uploads_folder(monkeypatch, tmp_path):
    folder = tmp_path / "nested" / "uploads"
    monkeypatch.setattr(get_settings(), "upload_dir", folder)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    assert folder.is_dir()


def test_secrets_are_masked_in_messages_and_tracebacks():
    key = get_settings().gemini_api_key
    try:
        raise RuntimeError(f"bad key {key}")
    except RuntimeError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed with %s", (key,), sys.exc_info())
    text = logs.RedactingFormatter(logs.FORMAT).format(record)
    assert key not in text
    assert text.count(logs.MASK) >= 2
