"""Shared Gemini client, retries and prompt loading."""

from functools import lru_cache
from pathlib import Path

from google import genai
from google.genai import types

from app.config import get_settings
from app.services import cache, retry
from app.services.calls import CallStats

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@lru_cache
def gemini() -> genai.Client:
    key = get_settings().gemini_api_key
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    # Retries are ours (services/retry.py), so the SDK makes a single attempt.
    options = types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1))
    return genai.Client(api_key=key, http_options=options)


@lru_cache
def load_prompt(version: str) -> str:
    return (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def generate(stats: CallStats, contents, config: types.GenerateContentConfig) -> types.GenerateContentResponse:
    key = None
    if get_settings().llm_cache_dir:
        key = cache.key_of("generate", stats.model, contents, config.model_dump(exclude_none=True, warnings=False))
    if key and (saved := cache.read(key)):
        response = types.GenerateContentResponse.model_validate(saved["response"])
        stats.latency_ms, stats.cached = saved["latency_ms"], True
    else:
        response, stats.latency_ms = retry.with_backoff(
            lambda: gemini().models.generate_content(model=stats.model, contents=contents, config=config)
        )
        if key:
            body = response.model_dump(mode="json", exclude_none=True, exclude={"sdk_http_response", "parsed"})
            cache.write(key, {"response": body, "latency_ms": stats.latency_ms})
    if usage := response.usage_metadata:
        stats.tokens_in = usage.prompt_token_count
        # Thinking tokens are billed as output.
        stats.tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    return response
