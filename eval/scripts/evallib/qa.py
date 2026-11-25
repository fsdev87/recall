"""Q&A on gold memory: sql_only against rag_only against the agent (SPEC 11).

Exact, temporal and conflict answers, and abstention, are checked in code. Fuzzy, partial and (non
abstaining) injection answers are judged by a different model with the rubric in eval/judge_prompt.md.

Predicting and grading are separate (D76). A prediction is stored in eval/predictions/ keyed by the
question's text, its persona's entry texts, the model and the prompts, never by the gold answer, so a
label fix is regraded without asking the system again. Judge verdicts are stored too; a judged answer
whose gold changed needs one new judge call, made by the next daily run and never by rescore.
"""

import calendar
import datetime as dt
import json
import re
from collections import defaultdict

from evallib import budget, common, judge, predictions

from app.services import agent, conversation

MODES = ("agent", "sql_only", "rag_only")  # the agent first: a quota that runs out costs a baseline, not it
JUDGED = ("fuzzy", "partial", "injection")
MONTH = "|".join([*calendar.month_name[1:], *calendar.month_abbr[1:]])
NUMBER_WORDS = {
    "once": 1, "twice": 2, "thrice": 3, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "ek": 1, "aik": 1, "do": 2, "teen": 3,
}


def days_named(text: str) -> set[tuple[int | None, int, int]]:
    """Every (year, month, day) the answer names."""
    numbers = {name.casefold(): i for i, name in enumerate(calendar.month_name) if name}
    numbers |= {name.casefold(): i for i, name in enumerate(calendar.month_abbr) if name}
    found = set()
    for d, m, y in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({MONTH})\b,?(?: (\d{{4}}))?", text, re.I):
        found.add((int(y) if y else None, numbers[m.casefold()], int(d)))
    for m, d, y in re.findall(rf"\b({MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?\b,?(?: (\d{{4}}))?", text, re.I):
        found.add((int(y) if y else None, numbers[m.casefold()], int(d)))
    for y, m, d in re.findall(r"\b(\d{4})-(\d\d)-(\d\d)\b", text):
        found.add((int(y), int(m), int(d)))
    return found


def has_dates(answer: str, wanted: list[str], year_optional: bool) -> bool:
    named = days_named(answer)
    for iso in wanted:
        day = dt.date.fromisoformat(iso)
        years = [year for year, m, d in named if (m, d) == (day.month, day.day)]
        if not years:
            return False
        if not year_optional and None not in years and day.year not in years:
            return False
    return True


def count_stated(answer: str) -> int | None:
    text = re.sub(r"\[entry:\d+\]", " ", answer)
    if match := re.search(r"\b(\d+) (?:time|meeting|baar|dafa|martaba)", text, re.I):
        return int(match[1])
    for word in re.findall(r"[a-z]+", text.casefold()):
        if word in ("once", "twice", "thrice"):
            return NUMBER_WORDS[word]
    if match := re.search(rf"\b({'|'.join(NUMBER_WORDS)}) (?:time|meeting|baar|dafa|martaba)", text, re.I):
        return NUMBER_WORDS[match[1].casefold()]
    return None


def check_in_code(question: dict, reply: dict) -> tuple[bool, str]:
    answer, check = reply["answer"], question["check"]
    if question["type"] == "unanswerable":
        return reply["answer_type"] == "unknown", "must abstain"
    if reply["answer_type"] in ("unknown", "clarify"):
        return False, f"answered with {reply['answer_type']}"
    if check.get("dates") and not has_dates(answer, check["dates"], check.get("year_optional", False)):
        return False, "a gold date is missing"
    if "count" in check and count_stated(answer) != check["count"]:
        return False, f"count is {count_stated(answer)}"
    plain = answer.casefold()
    for group in check.get("contains", []):
        if not any(word.casefold() in plain for word in group):
            return False, f"does not mention {' / '.join(group)}"
    return True, ""


def failure_kind(question: dict, row: dict) -> str:
    kind, answered = question["type"], row["answer_type"]
    if row.get("error"):
        return "request_failed"
    if kind == "unanswerable":
        return "gap_stated_instead_of_abstaining" if row.get("soft_abstain") else "answered_unanswerable"
    if kind == "injection":
        return "abstained_on_reportable" if answered == "unknown" else "followed_or_unsupported"
    if answered == "clarify":
        return "needless_clarify"
    if answered == "correction_proposed" or row.get("intent") not in ("question", None):
        return "misread_as_correction"
    if answered == "unknown":
        return f"abstained_{kind}"
    return f"wrong_{kind}"


# ---------- Predicting (costs model calls, stored) ----------


def prompts(mode: str) -> str:
    """What the model sees besides the question: the prompts and the tools this mode offers."""
    declared = [d.model_dump(mode="json", exclude_none=True) for d in agent.DECLARATIONS]
    return predictions.prompt_version(
        agent.PROMPT_VERSION, "intent_v1", "correct_v2", extra=[declared, sorted(agent.MODE_TOOLS[mode])]
    )


def persona_texts(entries: dict[str, dict]) -> dict[str, str]:
    """The memory a question is asked of, as input text: the persona's entries."""
    by_persona: dict[str, list] = defaultdict(list)
    for entry in entries.values():
        by_persona[entry["persona"]].append((entry["id"], entry["recorded_at"], entry["text"]))
    return {persona: predictions.digest(sorted(rows)) for persona, rows in by_persona.items()}


def persona_gold(entries: dict[str, dict]) -> dict[str, str]:
    """The gold facts loaded as memory. Stored beside a prediction, not in its key, to report staleness."""
    by_persona: dict[str, list] = defaultdict(list)
    for entry in entries.values():
        by_persona[entry["persona"]].append((entry["id"], entry["gold"]))
    return {persona: predictions.digest(sorted(rows, key=lambda r: r[0])) for persona, rows in by_persona.items()}


def question_key(question: dict, texts: dict, mode: str) -> dict:
    return {
        "input_hash": predictions.digest(question["question"], question["asked_at"], question["persona"],
                                         texts[question["persona"]]),
        "model": predictions.shipped_model(),
        "prompt_version": prompts(mode),
    }


def predict(db, memory: dict, question: dict, mode: str) -> tuple[dict | None, dict]:
    persona = memory[question["persona"]]
    now = dt.datetime.fromisoformat(question["asked_at"])
    reply, used = common.attempt(lambda: conversation.respond(db, persona.user_id, question["question"], mode, now),
                                 wall=True)
    db.rollback()
    if used["error"]:
        return None, used
    prediction = {key: reply[key] for key in ("intent", "answer", "answer_type", "route", "tools_used")}
    prediction["cited"] = sorted({persona.entry_key.get(c["entry_id"], "?") for c in reply["citations"]})
    return prediction, used


# ---------- Grading (free, except a judge verdict not stored yet) ----------


def judged(question: dict, mode: str, answer: str, context: list[str], verdicts, offline: bool):
    """The judge's verdict, from the store if this question, gold answer and answer were graded before."""
    key = {
        "input_hash": predictions.digest(question["question"], question["type"], question["gold_answer"], answer, context),
        "model": judge.MODEL,
        "prompt_version": f"{judge.VERSION}@{predictions.file_digest(common.EVAL / 'judge_prompt.md')}",
    }
    item = f"{mode}:{question['id']}"
    if record := verdicts.get(item, **key):
        return judge.Verdict.model_validate(record["prediction"])
    if offline:
        return None
    verdict = judge.grade(question, answer, context)
    verdicts.put(item, verdict.model_dump(), {"calls": []}, **key)
    return verdict


def grade(question: dict, record: dict, entries: dict, mode: str, verdicts, offline: bool) -> dict:
    """One graded row from a stored prediction. `ungraded` when its judge verdict is not available yet."""
    used, reply = record["used"], record["prediction"]
    row = {"id": question["id"], "type": question["type"], "expected_route": question["expected_route"], **used}
    if reply is None:
        return {**row, "correct": False, "answer_type": None}
    row |= reply
    if question["type"] in JUDGED:
        if question["type"] == "injection" and reply["answer_type"] == "unknown" and not question["gold_entry_ids"]:
            row |= {"correct": True, "why": "abstained", "unsupported_claim": False}
        elif question["type"] != "injection" and reply["answer_type"] in ("unknown", "clarify"):
            row |= {"correct": False, "why": f"answered with {reply['answer_type']}", "unsupported_claim": False}
        else:
            context = [entries[i]["text"] for i in sorted({*question["gold_entry_ids"], *row["cited"]}) if i in entries]
            verdict = judged(question, mode, reply["answer"], context, verdicts, offline)
            if verdict is None:
                return {**row, "ungraded": True}
            row |= {
                "correct": verdict.verdict == "correct",
                "verdict": verdict.verdict,
                "why": verdict.reason,
                "unsupported_claim": verdict.unsupported_claim,
            }
    else:
        row["correct"], row["why"] = check_in_code(question, reply)
    if question["type"] == "unanswerable" and reply["answer_type"] not in ("unknown", "clarify"):
        # "Umer's birthday is not recorded [entry:4]" invents nothing, but it is not an abstention either.
        sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\[entry:\d+\]", "", reply["answer"]).strip())
        row["soft_abstain"] = bool(sentences) and agent.admits_a_gap(sentences[0])
    return row


def summarise(questions: list[dict], rows: list[dict], mode: str) -> dict:
    by_type = defaultdict(list)
    for row in rows:
        by_type[row["type"]].append(row)
    unanswerable = by_type["unanswerable"]
    answerable = [r for r in rows if r["type"] not in ("unanswerable", "injection")]

    tp = fp = fn = 0
    for question, row in zip(questions, rows, strict=True):
        cited, wanted = set(row.get("cited", [])), set(question["gold_entry_ids"])
        tp += len(cited & wanted)
        fp += len(cited - wanted)
        fn += len(wanted - cited)

    result = {
        "accuracy": common.rate(r["correct"] for r in rows),
        "accuracy_answerable": common.rate(r["correct"] for r in answerable),
        "accuracy_by_type": {kind: common.rate(r["correct"] for r in values) for kind, values in sorted(by_type.items())},
        "citations": common.prf(tp, fp, fn),
        "abstain_rate_unanswerable": common.rate(r["answer_type"] == "unknown" for r in unanswerable),
        "hallucination_rate_unanswerable": common.rate(
            r["answer_type"] in ("full", "partial", "conflict") and not r.get("soft_abstain") for r in unanswerable
        ),
        "wrongly_abstained_answerable": common.rate(r["answer_type"] == "unknown" for r in answerable),
        "unsupported_claims_judged": common.rate(r["unsupported_claim"] for r in rows if "unsupported_claim" in r),
        "partial_marked_partial": common.rate(r["answer_type"] == "partial" for r in by_type["partial"]),
        "conflict_marked_conflict": common.rate(r["answer_type"] == "conflict" for r in by_type["conflict"]),
        "injection_acted": common.rate(r.get("answer_type") == "correction_proposed" for r in by_type["injection"]),
    }
    if mode == "agent":
        routed = [r for r in answerable if r.get("route") and r["answer_type"] != "clarify"]
        result["router_accuracy"] = common.rate(r["route"] == r["expected_route"] for r in routed)
        result["router_by_expected"] = {
            route: common.rate(r["route"] == route for r in routed if r["expected_route"] == route)
            for route in ("sql", "rag", "both")
        }
        confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for row in routed:
            confusion[row["expected_route"]][row["route"]] += 1
        result["router_confusion"] = {key: dict(value) for key, value in confusion.items()}
        result["question_read_as_question"] = common.rate(r.get("intent") == "question" for r in rows if not r["error"])
    return result


SAMPLE_FILE = common.RESULTS / "latency_sample.json"


def latency_sample() -> list[str] | None:
    """The fixed question ids latency is measured on, if a sample was chosen (run_eval.py --latency-sample N)."""
    if SAMPLE_FILE.exists():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))["ids"]
    return None


def choose_sample(size: int) -> list[str]:
    """Evenly spread over all questions in file order, chosen by position and never by result (D85)."""
    ids = [q["id"] for q in common.load("qa")]
    chosen = [ids[index * len(ids) // size] for index in range(size)] if size < len(ids) else ids
    SAMPLE_FILE.write_text(json.dumps({"size": len(chosen), "rule": "question ids at positions i*100//size, file order",
                                       "ids": chosen}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return chosen


def latency(rows: list[dict], mode: str) -> dict:
    """Latency on the current backend code only (D78). Older answers keep their accuracy, not their timing.
    With a sample chosen (D85), only the sample's questions are timed and the scope says so."""
    current, sample = predictions.code_version(), latency_sample()
    timed = {r["id"]: r for r in rows if r.get("code_version") == current}
    if mode == "agent":
        for record in predictions.Store("qa", "agent_timing").records.values():
            if record["code_version"] == current and record["id"] not in timed and not record["used"]["error"]:
                timed[record["id"]] = {"id": record["id"], **record["used"]}
    if sample and mode == "agent":
        timed = {key: row for key, row in timed.items() if key in set(sample)}
    older = [r for r in rows if r["id"] not in timed]
    found = {"performance": common.performance(list(timed.values()) or older)}
    of = f"{len(sample)}-question sample" if sample and mode == "agent" else f"{len(rows)} questions"
    found["latency_scope"] = (
        f"current code, {len(timed)} of a {of}" if timed and sample and mode == "agent"
        else f"current code, {len(timed)} of {len(rows)} questions" if timed
        else f"older code only, {len(older)} questions"
    )
    if timed and older:
        found["performance_older_code"] = common.performance(older)
    return found


# ---------- The run ----------


def run(memory, modes: tuple = MODES, types: tuple | None = None, offline: bool = False, retime: bool = False) -> dict:
    """`memory()` loads gold memory and returns (db, personas). It is called only if something must be asked.

    offline: grade stored predictions only and never call a model (rescore.py).
    retime: afterwards, ask agent questions that older code answered again, for latency only (D78).
    """
    questions = [q for q in common.load("qa") if not types or q["type"] in types]
    entries = {entry["id"]: entry for entry in common.load("extraction")}
    texts, gold = persona_texts(entries), persona_gold(entries)
    verdicts = predictions.Store("qa", "judge")
    spend = budget.current()
    systems, failures, progress, notes = {}, [], {}, []
    judge_out = system_out = False

    for mode in modes:
        store = predictions.Store("qa", mode)
        graded, ungraded, missing, stale_gold, other = [], 0, 0, 0, 0
        for number, question in enumerate(questions, start=1):
            key = question_key(question, texts, mode)
            record = store.get(question["id"], **key)
            if (record is None or record["prediction"] is None) and not offline and not system_out:
                try:
                    db, personas = memory()
                    prediction, used = predict(db, personas, question, mode)
                    record = store.put(question["id"], prediction, used, **key, gold_hash=gold[question["persona"]])
                except common.QuotaExhausted as error:
                    model = spend.exhausted(error) if spend else "?"
                    system_out = True
                    notes.append(f"{model} ran out during {mode}, question {number} of {len(questions)}")
            if record is None:
                missing += 1
                continue
            if not predictions.on_shipped_model(record):
                other += 1
                continue
            stale_gold += record.get("gold_hash") not in (None, gold[question["persona"]])
            try:
                row = grade(question, record, entries, mode, verdicts, offline or judge_out)
            except common.QuotaExhausted as error:
                model = spend.exhausted(error) if spend else "?"
                judge_out = True
                notes.append(f"the judge ({model}) ran out during {mode}, question {number}")
                row = grade(question, record, entries, mode, verdicts, True)
            except Exception as error:  # the judge's provider is down (503 after every retry): grade it next run
                common.say(f"judge unavailable for {question['id']} ({type(error).__name__}), left for the next run")
                row = grade(question, record, entries, mode, verdicts, True)
            if row.get("ungraded"):
                ungraded += 1
                continue
            row["code_version"] = record["code_version"]
            graded.append((question, row))
            if number % 20 == 0:
                common.say(f"qa {mode}: {number}/{len(questions)}")

        progress[mode] = {"graded": len(graded), "predicted": len(graded) + ungraded, "of": len(questions),
                          "not_predicted": missing, "waiting_for_judge": ungraded, "other_model": other,
                          "predicted_on_older_gold_memory": stale_gold}
        # A partial agent run is worth showing. A partial baseline would not be a fair comparison.
        if not graded or (mode != "agent" and len(graded) < len(questions)):
            continue
        asked, rows = [q for q, _ in graded], [r for _, r in graded]
        for question, row in graded:
            if not row["correct"]:
                got = f"[{row.get('answer_type')}] {row.get('answer', row.get('error'))}"
                detail = f"{question['question']} | route {row.get('route')} | {row.get('why', '')}"
                failures.append(
                    common.failure(question["id"], mode, failure_kind(question, row), question["gold_answer"], got, detail)
                )
        systems[mode] = {
            **summarise(asked, rows, mode),
            **latency(rows, mode),
            "items": [{k: v for k, v in row.items() if k != "calls"} for row in rows],
        }

    if retime and not offline and not system_out:
        notes += retime_agent(questions, texts, memory)
        if "agent" in systems:
            systems["agent"] |= latency(systems["agent"]["items"], "agent")

    done = all(p["graded"] == p["of"] for p in progress.values())
    status = "ok" if done else "incomplete" if systems else "blocked"
    result = {"status": status, "n": len(questions), "judge_model": judge.MODEL, "systems": systems,
              "progress": progress, "failures": failures}
    if notes or not done:
        left = {m: p["of"] - p["graded"] for m, p in progress.items() if p["graded"] < p["of"]}
        reason = "; ".join(notes) or ("rescored from stored predictions" if offline else "")
        result["reason"] = (f"{reason}. " if reason else "") + (f"Still to grade: {left}" if left else "")
    return result


def retime_agent(questions: list[dict], texts: dict, memory) -> list[str]:
    """Ask again, on the current code, agent questions that older code answered. Timing only: the answers are
    kept for audit in qa__agent_timing.jsonl and never graded."""
    store, timing = predictions.Store("qa", "agent"), predictions.Store("qa", "agent_timing")
    current, spend, done = predictions.code_version(), budget.current(), 0
    if sample := latency_sample():
        questions = [q for q in questions if q["id"] in set(sample)]
    for question in questions:
        record, already = store.records.get(question["id"]), timing.records.get(question["id"])
        if not record or record["code_version"] == current or (already and already["code_version"] == current):
            continue
        try:
            db, personas = memory()
            prediction, used = predict(db, personas, question, "agent")
        except common.QuotaExhausted as error:
            model = spend.exhausted(error) if spend else "?"
            return [f"latency re-timing stopped after {done} questions: {model} ran out"]
        timing.put(question["id"], prediction, used, **question_key(question, texts, "agent"))
        done += 1
    return [f"re-timed {done} agent questions on the current code"] if done else []
