"""The input box: a question goes to the read-only agent, a correction becomes a proposal (SPEC 6.7)."""

import datetime as dt
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.services import agent, corrections, intent

# The intent label and the agent's first model call do not depend on each other, so they run together.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="intent")


def respond(db: Session, user_id: uuid.UUID, text: str, mode: str = "agent", now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    if mode != "agent":
        return agent.answer_question(db, user_id, text, mode, now=now)  # the baselines only answer questions

    started = time.perf_counter()
    pending = _POOL.submit(intent.classify, text)
    # The agent waits for the label before it runs any tool, so a correction costs one unused model call
    # and never a tool. A quota error in the classifier is raised here, as before.
    try:
        answer = agent.answer_question(db, user_id, text, mode, now=now, gate=lambda: pending.result().intent == "question")
    except Exception:
        if pending.result().intent == "question":
            raise
        answer = None  # the speculative first call failed, and a correction never needed it
    found = pending.result()
    if found.intent == "question" and answer is not None:
        answer["latency_ms"] = round((time.perf_counter() - started) * 1000)
        return answer

    proposal = corrections.propose(db, user_id, text, found.names, now)
    db.commit()  # the only write /ask makes: a proposal, which changes no fact
    latency_ms = round((time.perf_counter() - started) * 1000)
    agent.log_route(mode, "sql", proposal.tools_used, latency_ms, corrections.PROMPT_VERSION)
    return {
        "intent": found.intent,
        "answer": proposal.answer,
        "answer_type": proposal.answer_type,
        "citations": agent.citations(db, user_id, proposal.entry_ids),
        "tools_used": proposal.tools_used,
        "route": "sql",
        "latency_ms": latency_ms,
        "correction": proposal.correction,
        "options": proposal.options,
    }
