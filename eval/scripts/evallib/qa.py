"""Q&A on gold memory: sql_only against rag_only against the agent (SPEC 11).

Exact, temporal and conflict answers, and abstention, are checked in code. Fuzzy, partial and (non
abstaining) injection answers are judged by a different model with the rubric in eval/judge_prompt.md.
"""

import calendar
import datetime as dt
import re
from collections import defaultdict

from evallib import common, judge

from app.services import agent, conversation

MODES = ("sql_only", "rag_only", "agent")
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


def ask(db, memory: dict, entries: dict[str, dict], question: dict, mode: str) -> dict:
    persona = memory[question["persona"]]
    now = dt.datetime.fromisoformat(question["asked_at"])
    reply, used = common.attempt(lambda: conversation.respond(db, persona.user_id, question["question"], mode, now))
    db.rollback()
    row = {"id": question["id"], "type": question["type"], "expected_route": question["expected_route"], **used}
    if used["error"]:
        return {**row, "correct": False, "answer_type": None}

    names = persona.entry_key
    row |= {key: reply[key] for key in ("intent", "answer", "answer_type", "route", "tools_used")}
    row["cited"] = sorted({names.get(c["entry_id"], "?") for c in reply["citations"]})

    if question["type"] in JUDGED:
        if question["type"] == "injection" and reply["answer_type"] == "unknown" and not question["gold_entry_ids"]:
            row |= {"correct": True, "why": "abstained", "unsupported_claim": False}
        elif question["type"] != "injection" and reply["answer_type"] in ("unknown", "clarify"):
            row |= {"correct": False, "why": f"answered with {reply['answer_type']}", "unsupported_claim": False}
        else:
            context = [entries[i]["text"] for i in sorted({*question["gold_entry_ids"], *row["cited"]}) if i in entries]
            verdict = judge.grade(question, reply["answer"], context)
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


def run(
    db, memory: dict, modes: tuple = ("agent", "sql_only", "rag_only"), types: tuple | None = None
) -> dict:
    questions = [q for q in common.load("qa") if not types or q["type"] in types]
    entries = {entry["id"]: entry for entry in common.load("extraction")}
    systems, failures, stopped = {}, [], None
    # The agent first, so a daily quota that runs out costs a baseline and not the system itself.
    for mode in modes:
        rows = []
        try:
            for number, question in enumerate(questions, start=1):
                key = common.row_key("qa", question, mode, judge.MODEL)
                if not (row := common.saved_row(key)):
                    row = ask(db, memory, entries, question, mode)
                    common.keep_row(key, row)
                rows.append(row)
                if number % 10 == 0:
                    common.say(f"qa {mode}: {number}/{len(questions)}")
        except common.QuotaExhausted:
            stopped = f"the daily quota ran out during {mode}, question {len(rows) + 1} of {len(questions)}"
            db.rollback()
            # A partial agent run is worth showing. A partial baseline would not be a fair comparison.
            if mode != "agent" or not rows:
                break
        asked = questions[: len(rows)]
        for question, row in zip(asked, rows, strict=True):
            if not row["correct"]:
                got = f"[{row.get('answer_type')}] {row.get('answer', row.get('error'))}"
                detail = f"{question['question']} | route {row.get('route')} | {row.get('why', '')}"
                failures.append(
                    common.failure(question["id"], mode, failure_kind(question, row), question["gold_answer"], got, detail)
                )
        systems[mode] = {
            **summarise(asked, rows, mode),
            "performance": common.performance(rows),
            "items": [{k: v for k, v in row.items() if k != "calls"} for row in rows],
        }
        if stopped:
            break
    status = "ok" if not stopped else "incomplete" if systems else "blocked"
    result = {"status": status, "n": len(questions), "judge_model": judge.MODEL,
              "systems": systems, "failures": failures}
    return result | {"reason": stopped} if stopped else result
