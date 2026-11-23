"""Shared Gemini client, retries and prompt loading."""

import logging
import time
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.services import cache, retry
from app.services.calls import CallStats, record_call

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
log = logging.getLogger("recall.llm")
RECHECK_S = 15 * 60
_exhausted_until: dict[str, float] = {}
# Called with the model name before every real Gemini request, retries included. Empty in the app; the
# evaluation installs its daily budget here (eval/scripts/evallib/budget.py).
request_hooks: list = []


def before_request(model: str) -> None:
    for hook in request_hooks:
        hook(model)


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
    """`stats.model`, or the fallback model once that one's daily quota is gone. stats says which answered."""
    primary, fallback = stats.model, get_settings().gemini_fallback_model
    if not fallback or fallback == primary:
        return _generate(stats, contents, config)
    if time.monotonic() >= _exhausted_until.get(primary, 0):
        try:
            return _generate(stats, contents, config)
        except retry.QuotaExhausted:
            log.warning("daily quota of %s is used up, using %s", primary, fallback)
            _exhausted_until[primary] = time.monotonic() + RECHECK_S
    stats.model = fallback
    return _generate(stats, contents, config)


def _generate(stats: CallStats, contents, config: types.GenerateContentConfig) -> types.GenerateContentResponse:
    key = None
    if get_settings().llm_cache_dir:
        key = cache.key_of("generate", stats.model, contents, config.model_dump(exclude_none=True, warnings=False))
    if key and (saved := cache.read(key)):
        response = types.GenerateContentResponse.model_validate(saved["response"])
        stats.latency_ms, stats.cached = saved["latency_ms"], True
    else:
        try:
            response, stats.latency_ms = retry.with_backoff(
                lambda: before_request(stats.model)
                or gemini().models.generate_content(model=stats.model, contents=contents, config=config)
            )
        except retry.QuotaExhausted as error:
            error.model = getattr(error, "model", None) or stats.model  # which model's quota is gone
            raise
        if key:
            body = response.model_dump(mode="json", exclude_none=True, exclude={"sdk_http_response", "parsed"})
            cache.write(key, {"response": body, "latency_ms": stats.latency_ms})
    if usage := response.usage_metadata:
        stats.tokens_in = usage.prompt_token_count
        # Thinking tokens are billed as output.
        stats.tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    return response


Output = TypeVar("Output", bound=BaseModel)


def structured(kind: str, version: str, contents, schema: type[Output], entry_id: int | None = None) -> Output:
    """One structured answer, retried once if it does not validate."""
    model = get_settings().gemini_model
    config = types.GenerateContentConfig(
        system_instruction=load_prompt(version),
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    request = contents
    for attempt in (1, 2):
        with record_call(kind, model=model, prompt_version=version, entry_id=entry_id) as stats:
            raw = generate(stats, request, config).text or ""
            try:
                return schema.model_validate_json(raw)
            except ValidationError:
                stats.ok = False
                if attempt == 2:
                    raise
        reminder = "Your last output did not match the schema. Return only valid JSON for the schema."
        request = [*contents, reminder] if isinstance(contents, list) else f"{contents}\n\n{reminder}"
    raise AssertionError("unreachable")
