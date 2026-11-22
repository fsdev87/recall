"""Conversational corrections on gold memory: right target, and no duplicates (SPEC 11)."""

import datetime as dt

from evallib import common

from sqlalchemy import func, select

from app.models import FACT_MODELS, PendingCorrection
from app.services import conversation, corrections, facts

COLUMNS = {
    ("event", "date"): "event_date",
    ("event", "time"): "event_time",
    ("event", "modality"): "modality",
    ("commitment", "date"): "due_date",
    ("commitment", "state"): "state",
}


def current_count(db, user_id) -> int:
    return sum(
        db.scalar(select(func.count(model.id)).where(model.user_id == user_id, facts.current(model)))
        for model in FACT_MODELS.values()
    )


def run(db, memory: dict) -> dict:
    items = common.load("corrections")
    rows, failures, stopped = [], [], None
    for item in items:
        try:
            key = common.row_key("corrections", item)
            if not (saved := common.saved_row(key)):
                row, wrong = check(db, memory, item)
                saved = {"row": row, "failures": wrong}
                if not row["error"]:
                    common.keep_row(key, saved)
        except common.QuotaExhausted:
            db.rollback()
            stopped = f"the daily quota ran out after {len(rows)} of {len(items)} corrections"
            break
        rows.append(saved["row"])
        failures += saved["failures"]
    if not rows:
        return {"status": "blocked", "reason": stopped, "failures": []}
    return finish(rows, failures, stopped)


def check(db, memory: dict, item: dict) -> tuple[dict, list[dict]]:
    failures = []
    persona = memory[item["persona"]]
    gold_type, gold_id = persona.facts[item["gold_target_fact"]]
    gold_versions = {v.id for v in facts.lineage(db, facts.get_owned(db, persona.user_id, gold_type, gold_id))}
    before = current_count(db, persona.user_id)
    db.rollback()

    now = dt.datetime.fromisoformat(item["asked_at"])
    reply, used = common.attempt(lambda: conversation.respond(db, persona.user_id, item["input"], now=now))
    row = {"id": item["id"], **used, "intent_right": False, "target_right": False, "value_right": False,
           "duplicates": 0, "applied": False}
    if used["error"]:
        db.rollback()
        failures.append(common.failure(item["id"], "agent", "request_failed", got=used["error"]))
        return row, failures

    expected_intent = "status_update" if item["gold_field"] == "state" else "correction"
    row["intent"] = reply["intent"]
    row["intent_right"] = reply["intent"] != "question"
    row["intent_exact"] = reply["intent"] == expected_intent
    expected = f"{item['gold_target_fact']} {item['gold_field']}={item['gold_new_value']}"
    proposal = reply["correction"]
    if proposal is None:
        kind = "read_as_question" if reply["intent"] == "question" else f"no_proposal_{reply['answer_type']}"
        failures.append(common.failure(item["id"], "agent", kind, expected, reply["answer"], item["input"]))
        db.rollback()
        return row, failures

    correction_id, fact_type, fact_id = proposal.id, proposal.fact_type, proposal.fact_id
    column, value = proposal.field, proposal.new_value
    wanted = item["gold_new_value"] + (":00" if item["gold_field"] == "time" else "")
    row["target_right"] = fact_type == gold_type and fact_id in gold_versions
    row["value_right"] = row["target_right"] and column == COLUMNS.get((gold_type, item["gold_field"])) and value == wanted
    row["proposed"] = f"{fact_type}:{fact_id} {column}={value}"
    if not row["target_right"]:
        failures.append(common.failure(item["id"], "agent", "wrong_target", expected, reply["answer"], item["input"]))
    elif not row["value_right"]:
        failures.append(common.failure(item["id"], "agent", "wrong_value", expected, row["proposed"], item["input"]))

    if row["target_right"]:  # a wrong target would spoil the memory the next items are tested on
        corrections.apply(db, persona.user_id, correction_id)
        db.commit()
        corrections.apply(db, persona.user_id, correction_id)  # applying twice must still add nothing
        db.commit()
        db.expire_all()
        row["applied"] = True
        row["duplicates"] = abs(current_count(db, persona.user_id) - before)
        proposals = db.scalar(
            select(func.count(PendingCorrection.id)).where(
                PendingCorrection.user_id == persona.user_id,
                PendingCorrection.input_text == item["input"],
            )
        )
        row["duplicates"] += proposals - 1
        if row["duplicates"]:
            failures.append(common.failure(item["id"], "agent", "duplicate_created", "0", str(row["duplicates"])))
    return row, failures


def finish(rows: list[dict], failures: list[dict], stopped: str | None) -> dict:
    metrics = {
        "recognised_as_correction": common.rate(r["intent_right"] for r in rows),
        "intent_label_exact": common.rate(r.get("intent_exact", False) for r in rows),
        "correct_target_rate": common.rate(r["target_right"] for r in rows),
        "correct_target_and_value": common.rate(r["value_right"] for r in rows),
        "applied": sum(r["applied"] for r in rows),
        "duplicates_created": sum(r["duplicates"] for r in rows),
        "performance": common.performance(rows),
        "items": [{k: v for k, v in r.items() if k != "calls"} for r in rows],
    }
    result = {"status": "ok", "n": len(rows), "systems": {"agent": metrics}, "failures": failures}
    return result | {"status": "incomplete", "reason": stopped} if stopped else result
