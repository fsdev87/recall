import json
import logging

from google.genai import types
from pydantic import ValidationError

from app.config import get_settings
from app.schemas import Extraction
from app.services import llm
from app.services.calls import record_call

log = logging.getLogger("recall.extract")
PROMPT_VERSION = "extract_v1"


def extract(transcript: str, entry_id: int | None = None) -> Extraction | None:
    """Validated facts, or None if both attempts are invalid (the caller marks needs_review).

    API errors are raised: those are failures, not something for a person to review.
    """
    model = get_settings().gemini_model
    config = types.GenerateContentConfig(
        system_instruction=llm.load_prompt(PROMPT_VERSION),
        response_mime_type="application/json",
        response_json_schema=Extraction.model_json_schema(),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    request = "Transcript (JSON-encoded string):\n" + json.dumps(transcript, ensure_ascii=False)
    prompt = request

    for attempt in (1, 2):
        with record_call("extract", model=model, prompt_version=PROMPT_VERSION, entry_id=entry_id) as stats:
            raw = llm.generate(stats, prompt, config).text or ""
            try:
                return Extraction.model_validate_json(raw, context={"transcript": transcript})
            except ValidationError as error:
                stats.ok = False
                problems = error.json(include_url=False, include_input=False, include_context=False)
                log.warning("entry %s: invalid extraction on attempt %s", entry_id, attempt)
        prompt = (
            f"{request}\n\nYour previous output:\n{raw}\n\nIt failed validation:\n{problems}\n\n"
            "Return the corrected JSON."
        )
    return None
