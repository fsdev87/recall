"""LLM-as-judge with a fixed rubric (eval/judge_prompt.md). A different model from the system under test."""

import json
from typing import Literal

from evallib import common

from google.genai import types
from pydantic import BaseModel, ConfigDict

from app.services import llm
from app.services.calls import record_call

MODEL = "gemini-3.1-flash-lite"
VERSION = "judge_v1"


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["correct", "partly", "wrong"]
    unsupported_claim: bool
    reason: str


def grade(question: dict, answer: str, entries: list[str]) -> Verdict:
    prompt = json.dumps(
        {
            "question": question["question"],
            "type": question["type"],
            "gold_answer": question["gold_answer"],
            "entries": entries,
            "assistant_answer": answer,
        },
        ensure_ascii=False,
        indent=1,
    )
    config = types.GenerateContentConfig(
        system_instruction=(common.EVAL / "judge_prompt.md").read_text(encoding="utf-8"),
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=Verdict.model_json_schema(),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    # Outside common.attempt(), so grading never counts towards the system's latency or cost.
    with record_call("eval.judge", model=MODEL, prompt_version=VERSION) as stats:
        return Verdict.model_validate_json(llm.generate(stats, prompt, config).text or "")
