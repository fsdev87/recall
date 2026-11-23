"""Exponential backoff for provider calls (Gemini, Groq)."""

import logging
import random
import re
import threading
import time
from collections.abc import Callable
from typing import TypeVar

from app.config import get_settings

log = logging.getLogger("recall.retry")
T = TypeVar("T")
RETRYABLE = {408, 429, 500, 502, 503, 504}
_waited = 0.0
_waited_lock = threading.Lock()


def waited_s() -> float:
    """Seconds slept in backoff so far, in every thread. Evaluation subtracts it from wall time (D78)."""
    return _waited


class QuotaExhausted(RuntimeError):
    """The daily quota is gone, so waiting will not help."""


def _status(error: Exception) -> int | None:
    for name in ("code", "status_code"):
        if isinstance(value := getattr(error, name, None), int):
            return value
    return None


def is_transient(error: Exception) -> bool:
    status = _status(error)
    if status is not None:
        return status in RETRYABLE
    name = type(error).__name__
    return "Timeout" in name or "Connect" in name or "RemoteProtocol" in name


def _requested_delay(error: Exception) -> float | None:
    """Both providers say how long to wait in the body of a 429."""
    text = str(error)
    if match := re.search(r"retryDelay'?\"?: *'?\"?(\d+(?:\.\d+)?)s", text):
        return float(match[1])
    if match := re.search(r"try again in (?:(\d+)m)?(\d+(?:\.\d+)?)s", text):
        return int(match[1] or 0) * 60 + float(match[2])
    return None


def with_backoff(call: Callable[[], T]) -> tuple[T, int]:
    """(result, latency of the attempt that worked in ms). Waiting is not latency."""
    settings = get_settings()
    for attempt in range(1, settings.llm_max_attempts + 1):
        started = time.perf_counter()
        try:
            return call(), round((time.perf_counter() - started) * 1000)
        except Exception as error:
            if _status(error) == 429 and "PerDay" in str(error):
                raise QuotaExhausted("the daily free-tier quota is used up") from error
            if attempt == settings.llm_max_attempts or not is_transient(error):
                raise
            delay = max(2.0**attempt, _requested_delay(error) or 0)
            delay = min(delay, settings.llm_max_wait_s) + random.uniform(0, 1)
            log.warning("provider error %s, retrying in %.1fs (attempt %s)", _status(error), delay, attempt)
            global _waited
            with _waited_lock:
                _waited += delay
            time.sleep(delay)
    raise AssertionError("unreachable")
