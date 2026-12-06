"""Human evaluation kit (A4, D6): two identical rating sheets, one for Mustafa and one for Aleena.

    python eval/scripts/make_rating_sheets.py

Rows (chosen by position, never by result, so nobody picks easy ones):
  qa-*     30 Q&A answers from the agent's latest stored predictions, every third question the LLM judge
           grades (types fuzzy, partial, injection), with the question, gold answer and the gold entries
  refl-*   30 sentences the model wrote in F7 reflections (latest eval/results/reflection_*.json), every
           k-th, with the facts the sentence cites

Each person fills in the sheet ALONE, without looking at the other sheet or at the judge's verdicts, using
eval/human_rating/GUIDE.md. Then: python eval/scripts/score_ratings.py
Writes eval/human_rating/sheet_mustafa.xlsx, sheet_aleena.xlsx and items.json (the key, not for raters).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

OUT = common.EVAL / "human_rating"
JUDGED_TYPES = ("fuzzy", "partial", "injection")
PER_PART = 30


def latest_predictions(name: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    path = common.EVAL / "predictions" / f"{name}__gemini-3.5-flash-lite.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("prediction"):
            found[record["id"]] = record  # later lines are newer
    return found


def qa_rows() -> list[dict]:
    entries = {e["id"]: e for e in common.load("extraction")}
    answers = latest_predictions("qa__agent")
    judged = [q for q in common.load("qa") if q["type"] in JUDGED_TYPES and q["id"] in answers]
    step = max(1, len(judged) // PER_PART)
    rows = []
    for question in judged[::step][:PER_PART]:
        context = "\n".join(f"[{i}] {entries[i]['text']}" for i in question["gold_entry_ids"] if i in entries)
        rows.append({
            "item_id": f"qa-{question['id']}", "part": "Q&A", "type": question["type"],
            "question_or_facts": f"Q: {question['question']}\nGold answer: {question['gold_answer']}\n\nEntries:\n{context}",
            "output": answers[question["id"]]["prediction"]["answer"],
        })
    return rows


def reflection_rows() -> list[dict]:
    runs = sorted((common.EVAL / "results").glob("reflection_*.json"))
    if not runs:
        print("no reflection results yet: run eval/scripts/reflection_eval.py first; sheets get Q&A rows only")
        return []
    result = json.loads(runs[-1].read_text(encoding="utf-8"))
    candidates = []
    for row in result["rows"]:
        content = (row.get("llm") or {}).get("content") or {}
        if content.get("generator") != "llm":
            continue
        facts = {f["ref"]: f for f in content.get("facts", [])}
        fallback = set(content.get("fallback_sections", []))
        for section in content["sections"]:
            if section["key"] in fallback:
                continue  # template text, not the model's
            for number, sentence in enumerate(section["sentences"]):
                cited = "\n".join(
                    "- " + "; ".join(f"{k}: {v}" for k, v in facts[r]["data"].items()) for r in sentence["refs"] if r in facts
                )
                candidates.append({
                    "item_id": f"refl-{row['persona']}-{row['week_start']}-{section['key']}-{number}",
                    "part": "Reflection", "type": section["title"],
                    "question_or_facts": f"Week of {row['week_start']}. Facts this sentence cites:\n{cited}",
                    "output": sentence["text"],
                })
    step = max(1, len(candidates) // PER_PART)
    return candidates[::step][:PER_PART]


def sheet(rows: list[dict], path: Path) -> None:
    book = Workbook()
    page = book.active
    page.title = "rate"
    header = ["item_id", "part", "type", "question_or_facts", "output", "verdict", "unsupported", "comment"]
    page.append(header)
    for cell in page[1]:
        cell.font = Font(bold=True)
    for row in rows:
        page.append([row[h] if h in row else "" for h in header])
    verdict = DataValidation(type="list", formula1='"correct,partly,wrong"', allow_blank=True)
    unsupported = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    page.add_data_validation(verdict)
    page.add_data_validation(unsupported)
    verdict.add(f"F2:F{len(rows) + 1}")
    unsupported.add(f"G2:G{len(rows) + 1}")
    for column, width in zip("ABCDEFGH", (34, 11, 12, 80, 60, 11, 12, 30), strict=True):
        page.column_dimensions[column].width = width
    for line in page.iter_rows(min_row=2):
        for cell in line:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    book.save(path)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    rows = qa_rows() + reflection_rows()
    for person in ("mustafa", "aleena"):
        path = OUT / f"sheet_{person}.xlsx"
        if path.exists():
            print(f"{path.name} exists, not overwriting it (delete it to start again)")
            continue
        sheet(rows, path)
    (OUT / "items.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} rows: {sum(r['part'] == 'Q&A' for r in rows)} Q&A, {sum(r['part'] == 'Reflection' for r in rows)} reflection")
    return 0


if __name__ == "__main__":
    sys.exit(main())
