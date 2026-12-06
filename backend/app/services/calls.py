"""Writes a row to `calls` for every model, tool and calendar call."""

import logging
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass

from app.db import get_sessionmaker
from app.models import Call

log = logging.getLogger("recall.calls")

# Paid-tier USD per million tokens (input, output), from ai.google.dev pricing, November 2026.
TOKEN_PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-embedding-2": (0.20, 0.0),
}
AUDIO_PRICES_PER_HOUR = {"whisper-large-v3": 0.111, "whisper-large-v3-turbo": 0.04}


@dataclass
class CallStats:
    model: str | None
    tokens_in: int | None = None
    tokens_out: int | None = None
    audio_seconds: float | None = None
    ok: bool = True
    error: str | None = None  # the exception type only: messages can carry user text
    latency_ms: int | None = None  # set by the caller when backoff or the cache would distort it
    cached: bool = False

    @property
    def cost_usd(self) -> float | None:
        if self.audio_seconds is not None and self.model in AUDIO_PRICES_PER_HOUR:
            return max(self.audio_seconds, 10) / 3600 * AUDIO_PRICES_PER_HOUR[self.model]  # 10 s minimum
        if self.tokens_in is not None and self.model in TOKEN_PRICES:
            price_in, price_out = TOKEN_PRICES[self.model]
            return (self.tokens_in * price_in + (self.tokens_out or 0) * price_out) / 1_000_000
        return None


# Evaluation runs listen here to total latency and cost without reading the shared table back.
observers: list[Callable[[str, CallStats, int], None]] = []


@contextmanager
def record_call(
    kind: str,
    *,
    model: str | None = None,
    prompt_version: str | None = None,
    entry_id: int | None = None,
) -> Iterator[CallStats]:
    stats = CallStats(model)
    started = time.perf_counter()
    try:
        yield stats
    except Exception as failure:
        stats.ok = False
        stats.error = type(failure).__name__
        raise
    finally:
        latency_ms = stats.latency_ms
        if latency_ms is None:
            latency_ms = round((time.perf_counter() - started) * 1000)
        for observe in observers:
            observe(kind, stats, latency_ms)
        log.info(
            "kind=%s model=%s prompt_version=%s entry_id=%s latency_ms=%s ok=%s",
            kind, stats.model, prompt_version, entry_id, latency_ms, stats.ok,
        )
        row = {
            "entry_id": entry_id,
            "kind": kind,
            "model": stats.model,  # the fallback, if that is what answered
            "prompt_version": prompt_version,
            "latency_ms": latency_ms,
            "tokens_in": stats.tokens_in,
            "tokens_out": stats.tokens_out,
            "cost_usd": stats.cost_usd,
            "ok": stats.ok,
            "error": stats.error,
        }
        try:
            submit(_save, row)
        except RuntimeError:
            _save(row)  # the interpreter is shutting down


# One background writer, so logging adds no round trip to a request. Python drains it at exit.
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="call-log")


def submit(write: Callable[[dict], None], row: dict) -> None:
    _writer.submit(write, row)


def _save(row: dict) -> None:
    try:
        # A separate session, so the row survives a rollback of the caller's transaction.
        with get_sessionmaker()() as db:
            db.add(Call(**row))
            db.commit()
    except Exception:
        log.exception("could not save the call log row for %s", row["kind"])
