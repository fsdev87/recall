"""Reading a screenshot (SPEC 6.8): Gemini vision, or the OCR + text LLM baseline behind SCREENSHOT_ENGINE."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings
from app.schemas import Category
from app.services import llm, ocr
from app.services.calls import record_call

Engine = Literal["vlm", "ocr"]
VLM_PROMPT, OCR_PROMPT = "vision_v2", "ocr_v2"  # v2 (A4): appointment, receipt, contact

# Only the bytes decide the type. A filename or content type from the client proves nothing.
_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
)


def image_type(data: bytes) -> tuple[str, str] | None:
    """(suffix, MIME type)"""
    for signature, suffix, mime in _SIGNATURES:
        if data.startswith(signature):
            return suffix, mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None


class Screenshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    title: str | None
    date_text: str | None
    time_text: str | None
    venue: str | None
    other_text: str
    confidence: float = Field(ge=0, le=1)


@dataclass(frozen=True)
class Reading:
    fields: Screenshot
    text: str  # everything read from the image
    engine: str
    prompt_version: str


def all_text(found: Screenshot) -> str:
    lines: list[str] = []
    for part in (found.title, found.date_text, found.time_text, found.venue, found.other_text):
        for line in (part or "").replace("\x00", "").splitlines():
            if (line := line.strip()) and line not in lines:
                lines.append(line)
    return "\n".join(lines)


def read(path: Path, entry_id: int | None = None, engine: Engine | None = None) -> Reading:
    engine = engine or get_settings().screenshot_engine
    if engine == "ocr":
        with record_call("ocr", model=ocr.engine_name(), entry_id=entry_id):
            text = ocr.read_text(path).replace("\x00", "")
        prompt = "OCR text (JSON-encoded string):\n" + json.dumps(text, ensure_ascii=False)
        found = llm.structured("screenshot.ocr", OCR_PROMPT, prompt, Screenshot, entry_id)
        return Reading(found, text, ocr.engine_name(), OCR_PROMPT)

    data = path.read_bytes()
    if not (kind := image_type(data)):
        raise ValueError("not a PNG, JPEG or WebP image")
    contents = [types.Part.from_bytes(data=data, mime_type=kind[1]), "Read this screenshot."]
    found = llm.structured("screenshot.vlm", VLM_PROMPT, contents, Screenshot, entry_id)
    return Reading(found, all_text(found), "vlm", VLM_PROMPT)
