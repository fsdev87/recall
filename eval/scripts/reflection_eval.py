"""F7 weekly reflection evaluation (A4, D90).

    python eval/scripts/reflection_eval.py

Test set: every persona-week of the verified gold memory (eval/datasets/extraction) that has at least one
confirmed fact, built with reflection.collect exactly as the app does. Each week is written twice: by the
template (no model) and by the model (prompt reflect_v1, one request on the evaluation key), and both go
through the app's own checks. Metrics, all computed by code:

  fact coverage      share of the week's facts cited by at least one sentence (the product rule is 100%)
  violations         final sentences that fail reflection.check (number not in its facts, inference word,
                     ref from another section or none): must be 0 in what the user sees
  model rejection    share of the model's own sentences the check rejected, by reason
  fallback sections  share of sections the template had to write because the model broke a rule
  words per fact     length, a readability proxy (the template is terse; the model should merge facts)

Faithfulness and readability as people judge them are rated by Mustafa and Aleena with the human rating
kit (make_rating_sheets.py); this script stores every reflection for that.
Writes eval/results/reflection_<time>.json.
"""

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import budget, common, goldload

from app import logs
from app.services import dates, reflection
from scripts import personas as test_users


def weeks_of(entries: list[dict]) -> list[dt.date]:
    days = {dates.local_date(dt.datetime.fromisoformat(e["recorded_at"])) for e in entries if e.get("recorded_at")}
    return sorted({reflection.week_of(day) for day in days})


def measure(content: dict, data: reflection.WeekData) -> dict:
    items = {item.ref: item for item in data.items}
    sentences = [(section["key"], reflection.Sentence(**s)) for section in content["sections"] for s in section["sentences"]]
    cited = {ref for _, s in sentences for ref in s.refs}
    violations = [s.text for key, s in sentences if reflection.check(s, items, key)]
    words = sum(len(s.text.split()) for _, s in sentences)
    return {
        "facts": len(items),
        "sentences": len(sentences),
        "coverage": len(cited & set(items)) / len(items) if items else 1.0,
        "violations": violations,
        "words_per_fact": round(words / len(items), 2) if items else 0.0,
        "sections": len(content["sections"]),
        "fallback_sections": len(content.get("fallback_sections", [])),
        "rejected": content.get("rejected_sentences", []),
        "generator": content["generator"],
    }


def main() -> int:
    logs.configure()
    common.setup()
    spend = budget.install(budget.DEFAULT)
    by_persona: dict[str, list[dict]] = {}
    for entry in common.load("extraction"):
        by_persona.setdefault(entry["persona"], []).append(entry)
    db = test_users.new_session()
    rows, notes = [], []
    try:
        memory = goldload.load_memory(db, embed=False)
        for key, persona in sorted(memory.items()):
            for week in weeks_of(by_persona.get(key, [])):
                data = reflection.collect(db, persona.user_id, week)
                db.rollback()
                if not data.items:
                    continue
                row = {"persona": key, "week_start": week.isoformat()}
                for mode, use_model in (("template", False), ("llm", True)):
                    try:
                        content = reflection.write(data, use_model=use_model)
                    except common.QuotaExhausted as error:
                        notes.append(f"{spend.exhausted(error) if spend else '?'} ran out at {key} {week}")
                        break
                    row[mode] = measure(content, data) | {"content": content}
                rows.append(row)
    finally:
        goldload.remove_all(db)
        db.close()

    def summary(mode: str) -> dict:
        done = [r[mode] for r in rows if mode in r]
        if not done:
            return {"n": 0}
        model_sentences = [r for r in done if r["generator"] == "llm"]
        rejected = Counter(x["reason"].split()[0] for r in done for x in r["rejected"])  # cites, number, inference
        written = sum(r["sentences"] for r in model_sentences) + sum(len(r["rejected"]) for r in model_sentences)
        return {
            "n": len(done),
            "facts": sum(r["facts"] for r in done),
            "mean_coverage": round(sum(r["coverage"] for r in done) / len(done), 4),
            "violations_shown": sum(len(r["violations"]) for r in done),
            "model_answered": len(model_sentences),  # the rest fell back whole (model error or quota)
            "fallback_section_rate": round(sum(r["fallback_sections"] for r in done) / max(1, sum(r["sections"] for r in done)), 3),
            "rejected_sentences": sum(len(r["rejected"]) for r in done),
            "rejection_rate": round(sum(len(r["rejected"]) for r in done) / written, 3) if written else None,
            "rejected_by_reason": dict(rejected),
            "mean_words_per_fact": round(sum(r["words_per_fact"] for r in done) / len(done), 2),
        }

    result = {"status": "ok" if not notes else "incomplete", "notes": notes, "prompt_version": reflection.PROMPT_VERSION,
              "summary": {mode: summary(mode) for mode in ("template", "llm")}, "rows": rows}
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = common.EVAL / "results" / f"reflection_{stamp}.json"
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    for mode, values in result["summary"].items():
        print(mode, values)
    print("saved", out.relative_to(common.EVAL.parent), *notes, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
