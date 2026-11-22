from functools import lru_cache
from pathlib import Path

from groq import Groq

from app.config import get_settings
from app.services.calls import record_call


@lru_cache
def _client() -> Groq:
    key = get_settings().groq_api_key
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    return Groq(api_key=key, timeout=120)


def transcribe(audio: Path, entry_id: int | None = None) -> str:
    model = get_settings().whisper_model
    with record_call("transcribe", model=model, entry_id=entry_id) as stats:
        result = _client().audio.transcriptions.create(
            model=model,
            file=(audio.name, audio.read_bytes()),
            response_format="verbose_json",  # includes the duration, which is what is billed
        )
        stats.audio_seconds = getattr(result, "duration", None)
    return result.text.strip()
