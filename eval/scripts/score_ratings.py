"""Scores the human evaluation (A4, D6): agreement between the two raters, and the LLM judge against them.

    python eval/scripts/score_ratings.py

Reads eval/human_rating/sheet_mustafa.xlsx and sheet_aleena.xlsx (make_rating_sheets.py). Reports per part
(Q&A, Reflection): how many rows both rated, percent agreement and Cohen's kappa on the verdict and on
"unsupported", the share each rater called correct, and for Q&A the judge's agreement and kappa with each
rater and with the rows where both raters agree. Writes eval/results/human_rating.json.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common
from kappa import kappa

from openpyxl import load_workbook

FOLDER = common.EVAL / "human_rating"
RATERS = ("mustafa", "aleena")


def read(person: str) -> dict[str, dict]:
    rows = load_workbook(FOLDER / f"sheet_{person}.xlsx", read_only=True).active.iter_rows(values_only=True)
    header = list(next(rows))
    out = {}
    for row in rows:
        record = dict(zip(header, row, strict=False))
        verdict = str(record.get("verdict") or "").strip().casefold()
        if record.get("item_id") and verdict:
            out[str(record["item_id"])] = {
                "part": record["part"], "verdict": verdict,
                "unsupported": str(record.get("unsupported") or "").strip().casefold() or "no",
            }
    return out


def judge_verdicts() -> dict[str, dict]:
    path = common.EVAL / "predictions" / "qa__judge__gemini-3.5-flash-lite.jsonl"
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record.get("prediction") and record["id"].startswith("agent:"):
            found["qa-" + record["id"].removeprefix("agent:")] = {
                "verdict": record["prediction"]["verdict"],
                "unsupported": "yes" if record["prediction"]["unsupported_claim"] else "no",
            }
    return found


def compare(pairs: list[tuple[str, str]]) -> dict:
    value = kappa(pairs)
    return {"n": len(pairs), "agreement": round(sum(a == b for a, b in pairs) / len(pairs), 3) if pairs else None,
            "kappa": None if value is None else round(value, 3)}


def main() -> int:
    if not all((FOLDER / f"sheet_{p}.xlsx").exists() for p in RATERS):
        print("Both sheets are needed: run make_rating_sheets.py and fill them in.")
        return 1
    first, second = (read(p) for p in RATERS)
    judge = judge_verdicts()
    report = {}
    for part in ("Q&A", "Reflection"):
        both = sorted(k for k in first.keys() & second.keys() if first[k]["part"] == part)
        if not both:
            continue
        entry = {
            "rated_by_both": len(both),
            "verdict": compare([(first[k]["verdict"], second[k]["verdict"]) for k in both]),
            "unsupported": compare([(first[k]["unsupported"], second[k]["unsupported"]) for k in both]),
            "correct_share": {p: round(sum(r[k]["verdict"] == "correct" for k in both) / len(both), 3)
                              for p, r in zip(RATERS, (first, second), strict=True)},
        }
        if part == "Q&A":
            judged = [k for k in both if k in judge]
            agreed = [k for k in judged if first[k]["verdict"] == second[k]["verdict"]]
            entry["judge_vs"] = {
                **{p: compare([(judge[k]["verdict"], r[k]["verdict"]) for k in judged])
                   for p, r in zip(RATERS, (first, second), strict=True)},
                "where_raters_agree": compare([(judge[k]["verdict"], first[k]["verdict"]) for k in agreed]),
            }
        report[part] = entry
    out = common.EVAL / "results" / "human_rating.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
