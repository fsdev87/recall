"""Logging that cannot print configured secrets.

Provider and driver errors quote what they were given: a Calendar HttpError contains the calendar id,
a Postgres connection error the host and user. Tracebacks are formatted here, so they are covered too.
"""

import logging
from functools import lru_cache
from urllib.parse import quote, unquote, urlsplit

from app.config import get_settings

MASK = "***"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


@lru_cache
def secret_values() -> tuple[str, ...]:
    settings = get_settings()
    found = {settings.database_url, settings.groq_api_key, settings.gemini_api_key, settings.gemini_eval_api_key,
             settings.google_calendar_id}
    try:
        url = urlsplit(settings.database_url)
        found |= {url.hostname or "", url.username or "", url.password or "", unquote(url.password or "")}
    except ValueError:
        pass  # an unparsable URL is still masked as a whole
    found |= {quote(value, safe="") for value in found}
    # Short values ("postgres") would mask ordinary words. Longest first, so a URL goes before its parts.
    return tuple(sorted((v for v in found if len(v) >= 10), key=len, reverse=True))


def redact(text: str) -> str:
    for value in secret_values():
        text = text.replace(value, MASK)
    return text


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def configure() -> None:
    root = logging.getLogger()
    if not any(isinstance(handler.formatter, RedactingFormatter) for handler in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(RedactingFormatter(FORMAT))
        root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpx2", "httpcore", "googleapiclient", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
