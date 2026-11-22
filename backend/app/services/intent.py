"""Intent classifier for the input box (SPEC 6.7)."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.services import llm, retry

log = logging.getLogger("recall.intent")
PROMPT_VERSION = "intent_v1"


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Literal["question", "correction", "status_update"]
    names: list[str]


def classify(text: str) -> Intent:
    try:
        found = llm.structured("intent", PROMPT_VERSION, f"Message: {text}", Intent)
    except retry.QuotaExhausted:
        raise  # or a correction would be answered as a question
    except Exception:
        # The safe label: answering a question writes nothing.
        log.exception("intent classification failed, treating the message as a question")
        return Intent(intent="question", names=[])
    found.names = [name for name in found.names if name.strip() and name.casefold() in text.casefold()]
    return found
