"""Conversational corrections on gold memory: right target, and no duplicates (SPEC 11).

Predictions are stored apart from scores (D76): what the system proposed (which gold fact, which field,
which value) and what applying it did. Grading compares that with the gold, so a label fix costs no calls.
Every item targets a different fact, so a resumed run needs no replay of earlier items.
"""

import datetime as dt

from evallib import budget, common, predictions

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


def item_key(item: dict) -> dict:
    return {
        "input_hash": predictions.digest(item["input"], item["asked_at"], item["persona"], item["setup_entry_ids"]),
        "model": predictions.shipped_model(),
        "prompt_version": predictions.prompt_version("intent_v1", "correct_v2"),
    }


def run(memory, offline: bool = False) -> dict:
    """`memory()` loads gold memory and returns (db, personas), only when something must be asked."""
    items = common.load("corrections")
    store, spend = predictions.Store("corrections", "agent"), budget.current()
    rows, failures, stopped, missing, other = [], [], None, 0, 0
    for number, item in enumerate(items, start=1):
        key = item_key(item)
        record = store.get(item["id"], **key)
        if (record is None or record["prediction"] is None) and not offline and not stopped:
            try:
                db, personas = memory()
                prediction, used = predict(db, personas, item)
                record = store.put(item["id"], prediction, used, **key)
            except common.QuotaExhausted as error:
                model = spend.exhausted(error) if spend else "?"
                stopped = f"{model} ran out at correction {number} of {len(items)}"
        if record is None:
            missing += 1
            continue
        if not predictions.on_shipped_model(record):
            other += 1
            continue
        row, wrong = grade(item, record)
        rows.append(row)
        failures += wrong
    if not rows:
        return {"status": "blocked", "reason": stopped or "no stored predictions", "failures": []}
    result = finish(rows, failures)
    if missing or other:
        reason = stopped or ("rescored from stored predictions" if offline else "")
        result |= {"status": "incomplete",
                   "reason": f"{reason}. {missing} not predicted yet, {other} on another model".strip(". ")}
    return result


def predict(db, memory: dict, item: dict) -> tuple[dict | None, dict]:
    persona = memory[item["persona"]]
    gold_type, gold_id = persona.facts[item["gold_target_fact"]]
    before = current_count(db, persona.user_id)
    db.rollback()

    now = dt.datetime.fromisoformat(item["asked_at"])
    reply, used = common.attempt(lambda: conversation.respond(db, persona.user_id, item["input"], now=now))
    if used["error"]:
        db.rollback()
        return None, used
    prediction = {"intent": reply["intent"], "answer": reply["answer"], "answer_type": reply["answer_type"],
                  "target": None, "fact_type": None, "column": None, "value": None, "applied": False, "duplicates": 0}
    proposal = reply["correction"]
    if proposal is None:
        db.rollback()
        return prediction, used

    prediction |= {"fact_type": proposal.fact_type, "column": proposal.field, "value": proposal.new_value,
                   "target": gold_name(db, persona, proposal.fact_type, proposal.fact_id)}
    if prediction["target"] == item["gold_target_fact"]:  # a wrong target would spoil the memory for later items
        corrections.apply(db, persona.user_id, proposal.id)
        db.commit()
        corrections.apply(db, persona.user_id, proposal.id)  # applying twice must still add nothing
        db.commit()
        db.expire_all()
        duplicates = abs(current_count(db, persona.user_id) - before)
        duplicates += db.scalar(
            select(func.count(PendingCorrection.id)).where(
                PendingCorrection.user_id == persona.user_id,
                PendingCorrection.input_text == item["input"],
            )
        ) - 1
        prediction |= {"applied": True, "duplicates": duplicates}
    else:
        db.rollback()
    return prediction, used


def gold_name(db, persona, fact_type: str, fact_id: int) -> str | None:
    """The gold id of the fact whose versions include fact_id, so the prediction holds no database ids."""
    for name, (kind, first_id) in persona.facts.items():
        if kind == fact_type:
            versions = {v.id for v in facts.lineage(db, facts.get_owned(db, persona.user_id, kind, first_id))}
            if fact_id in versions:
                return name
    return f"{fact_type}:unknown"


def grade(item: dict, record: dict) -> tuple[dict, list[dict]]:
    used, got = record["used"], record["prediction"]
    row = {"id": item["id"], **used, "intent_right": False, "target_right": False, "value_right": False,
           "duplicates": 0, "applied": False}
    if got is None:
        return row, [common.failure(item["id"], "agent", "request_failed", got=used["error"])]
    failures = []
    expected_intent = "status_update" if item["gold_field"] == "state" else "correction"
    row |= {"intent": got["intent"], "intent_right": got["intent"] != "question",
            "intent_exact": got["intent"] == expected_intent}
    expected = f"{item['gold_target_fact']} {item['gold_field']}={item['gold_new_value']}"
    if got["target"] is None:
        kind = "read_as_question" if got["intent"] == "question" else f"no_proposal_{got['answer_type']}"
        return row, [common.failure(item["id"], "agent", kind, expected, got["answer"], item["input"])]

    wanted = item["gold_new_value"] + (":00" if item["gold_field"] == "time" else "")
    row["target_right"] = got["target"] == item["gold_target_fact"]
    row["value_right"] = (row["target_right"] and got["column"] == COLUMNS.get((got["fact_type"], item["gold_field"]))
                          and got["value"] == wanted)
    row["proposed"] = f"{got['target']} {got['column']}={got['value']}"
    if not row["target_right"]:
        failures.append(common.failure(item["id"], "agent", "wrong_target", expected, got["answer"], item["input"]))
    elif not row["value_right"]:
        failures.append(common.failure(item["id"], "agent", "wrong_value", expected, row["proposed"], item["input"]))
    row |= {"applied": got["applied"], "duplicates": got["duplicates"]}
    if got["duplicates"]:
        failures.append(common.failure(item["id"], "agent", "duplicate_created", "0", str(got["duplicates"])))
    return row, failures


def finish(rows: list[dict], failures: list[dict]) -> dict:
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
    return {"status": "ok", "n": len(rows), "systems": {"agent": metrics}, "failures": failures}
