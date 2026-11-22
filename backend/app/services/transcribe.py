from functools import lru_cache
from pathlib import Path

from groq import Groq

from app.config import get_settings
from app.services import cache, retry
from app.services.calls import record_call


@lru_cache
def _client() -> Groq:
    key = get_settings().groq_api_key
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    return Groq(api_key=key, timeout=120, max_retries=0)


def transcribe(audio: Path, entry_id: int | None = None, model: str | None = None) -> str:
    model = model or get_settings().whisper_model
    with record_call("transcribe", model=model, entry_id=entry_id) as stats:
        data = audio.read_bytes()
        key = cache.key_of("transcribe", model, data)
        if saved := cache.read(key):
            text, duration = saved["text"], saved["duration"]
            stats.latency_ms, stats.cached = saved["latency_ms"], True
        else:
            result, stats.latency_ms = retry.with_backoff(
                lambda: _client().audio.transcriptions.create(
                    model=model,
                    file=(audio.name, data),
                    response_format="verbose_json",  # includes the duration, which is what is billed
                )
            )
            text, duration = result.text, getattr(result, "duration", None)
            cache.write(key, {"text": text, "duration": duration, "latency_ms": stats.latency_ms})
        stats.audio_seconds = duration
    return text.strip()
