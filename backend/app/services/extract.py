import json
import logging
from functools import lru_cache

from google.genai import types
from pydantic import ValidationError

from app.config import get_settings
from app.schemas import Extraction
from app.services import llm
from app.services.calls import record_call

log = logging.getLogger("recall.extract")

PROMPT_VERSION = "extract_v3"  # the rules plus few-shot examples
ZERO_SHOT_VERSION = "extract_v3_zero"  # the rules alone, the baseline in SPEC 11


class InvalidExtraction(Exception):
    """Both attempts failed validation. SPEC 6.2: fail the entry and keep the raw output."""

    def __init__(self, raw_outputs: list[str]):
        super().__init__("the extraction was invalid twice")
        self.raw_outputs = raw_outputs


def examples(version: str = PROMPT_VERSION) -> list[dict]:
    path = llm.PROMPTS_DIR / f"{version}_examples.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@lru_cache
def system_prompt(version: str = PROMPT_VERSION) -> str:
    if not (shots := examples(version)):
        return llm.load_prompt(version)
    parts = [llm.load_prompt(ZERO_SHOT_VERSION), "Examples (invented, never copy their content)"]
    for shot in shots:
        text, output = (json.dumps(shot[key], ensure_ascii=False) for key in ("text", "output"))
        parts.append(f"Entry text: {text}\nOutput: {output}")
    return "\n\n".join(parts)


def extract(raw_text: str, entry_id: int | None = None, version: str = PROMPT_VERSION) -> Extraction:
    model = get_settings().gemini_model
    config = types.GenerateContentConfig(
        system_instruction=system_prompt(version),
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=Extraction.model_json_schema(),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    request = "Entry text (JSON-encoded string):\n" + json.dumps(raw_text, ensure_ascii=False)
    prompt = request
    outputs: list[str] = []

    for attempt in (1, 2):
        with record_call("extract", model=model, prompt_version=version, entry_id=entry_id) as stats:
            raw = llm.generate(stats, prompt, config).text or ""
            outputs.append(raw)
            try:
                return Extraction.model_validate_json(raw, context={"raw_text": raw_text})
            except ValidationError as error:
                stats.ok = False
                problems = error.json(include_url=False, include_input=False, include_context=False)
                # The problems quote the entry, so they are not logged.
                log.warning("entry %s: invalid extraction on attempt %s", entry_id, attempt)
        prompt = (
            f"{request}\n\nYour previous output:\n{raw}\n\nIt failed validation:\n{problems}\n\n"
            "Return the corrected JSON."
        )
    raise InvalidExtraction(outputs)
