"""Urdu or Hindi script → Roman Urdu before extraction (A4, D96).

Whisper writes pure Urdu speech in Urdu script, sometimes in Hindi script. Everything after transcription
(the extraction prompt and its examples, the rule that every source span appears in the entry text, the
date rules for "kal" and "agle hafte", full-text search) is built for English and Roman Urdu. So an entry
with any word in those scripts is transliterated once, by the model, and the entry keeps the Roman Urdu
text. The original text goes to the audit log, and a voice entry keeps its audio.

Code checks the model's text before it is used: it must be in Latin letters, of a plausible length, and
every number in the original must still be there. If a check fails, the original text is kept, and the
entry fails visibly as before rather than being read from a rewritten text nobody can trust.
"""

import json
import logging
import re
import unicodedata

from pydantic import BaseModel

from app.services import llm

log = logging.getLogger("recall.romanise")

PROMPT_VERSION = "romanise_v1"
NEEDS_LETTERS = 3  # an entry with at least this many Urdu/Hindi-script letters is transliterated
LEFT_SHARE = 0.05  # at most this share may stay in those scripts afterwards


class Romanised(BaseModel):
    text: str


def _script(char: str) -> bool:
    code = ord(char)
    return (
        0x0600 <= code <= 0x06FF  # Arabic, used for Urdu
        or 0x0750 <= code <= 0x077F
        or 0xFB50 <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
        or 0x0900 <= code <= 0x097F  # Devanagari
    )


def script_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(map(_script, letters)) / len(letters) if letters else 0.0


def needs_romanising(text: str) -> bool:
    # Even a short phrase in Urdu script breaks extraction: a span quoted from it in Latin letters
    # is not in the text.
    return sum(_script(c) for c in text if c.isalpha()) >= NEEDS_LETTERS


def numbers(text: str) -> list[str]:
    """Every number, with Urdu, Arabic-Indic and Devanagari digits read as 0-9."""
    ascii_text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    return re.findall(r"\d+", ascii_text)


def acceptable(original: str, romanised: str) -> bool:
    if not romanised.strip() or script_share(romanised) > LEFT_SHARE:
        return False
    if not 0.5 <= len(romanised) / max(1, len(original)) <= 3.0:
        return False
    return all(number in numbers(romanised) for number in numbers(original))


def romanise(text: str, entry_id: int | None = None) -> str:
    """The text in Roman Urdu if it contains Urdu or Hindi script and the model's version passes the checks;
    otherwise the text unchanged. Raises only what the model call raises (quota, network)."""
    if not needs_romanising(text):
        return text
    request = "Entry text (JSON-encoded string):\n" + json.dumps(text, ensure_ascii=False)
    written = llm.structured("romanise", PROMPT_VERSION, request, Romanised, entry_id=entry_id).text.strip()
    if not acceptable(text, written):
        log.warning("entry %s: transliteration failed the checks, keeping the original text", entry_id)
        return text
    return written
