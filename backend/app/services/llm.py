"""Shared Gemini client and prompt loading."""

from functools import lru_cache
from pathlib import Path

from google import genai
from google.genai import types

from app.config import get_settings
from app.services.calls import CallStats

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@lru_cache
def gemini() -> genai.Client:
    key = get_settings().gemini_api_key
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    options = types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=3))
    return genai.Client(api_key=key, http_options=options)


@lru_cache
def load_prompt(version: str) -> str:
    return (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def generate(stats: CallStats, contents, config: types.GenerateContentConfig) -> types.GenerateContentResponse:
    response = gemini().models.generate_content(model=stats.model, contents=contents, config=config)
    if usage := response.usage_metadata:
        stats.tokens_in = usage.prompt_token_count
        # Thinking tokens are billed as output.
        stats.tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    return response
