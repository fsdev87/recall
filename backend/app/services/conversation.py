"""The input box: a question goes to the read-only agent, a correction becomes a proposal (SPEC 6.7)."""

import datetime as dt
import time
import uuid

from sqlalchemy.orm import Session

from app.services import agent, corrections, intent
from app.services.calls import record_call


def respond(db: Session, user_id: uuid.UUID, text: str, mode: str = "agent", now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    if mode != "agent":
        return agent.answer_question(db, user_id, text, mode, now=now)  # the baselines only answer questions

    started = time.perf_counter()
    found = intent.classify(text)
    if found.intent == "question":
        answer = agent.answer_question(db, user_id, text, mode, now=now)
        answer["latency_ms"] = round((time.perf_counter() - started) * 1000)
        return answer

    proposal = corrections.propose(db, user_id, text, found.names, now)
    db.commit()  # the only write /ask makes: a proposal, which changes no fact
    with record_call("route:sql", prompt_version=corrections.PROMPT_VERSION):
        pass
    return {
        "intent": found.intent,
        "answer": proposal.answer,
        "answer_type": proposal.answer_type,
        "citations": agent.citations(db, user_id, proposal.entry_ids),
        "tools_used": proposal.tools_used,
        "route": "sql",
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "correction": proposal.correction,
        "options": proposal.options,
    }
