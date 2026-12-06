"""Scores the human evaluation with one rater (A4, D95).

    python eval/scripts/score_single_rater.py

The two rating sheets were not independent: sheet_mustafa.xlsx matches sheet_aleena.xlsx on all 60
verdicts, all 60 "unsupported" marks and a free-text comment, and was saved after it. So no inter-rater
agreement is reported. This script reports Aleena's sheet (the first one saved) as a single rater: her
verdict shares per part, her unsupported-claim rate, and the LLM judge's agreement and Cohen's kappa with
her on Q&A. Writes eval/results/human_rating_single.json.
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from score_ratings import compare, judge_verdicts, read

from evallib import common

RATER = "aleena"


def main() -> int:
    rated = read(RATER)
    other = read("mustafa")
    shared = [k for k in rated if k in other]
    identical = sum(rated[k] == other[k] for k in shared)
    judge = judge_verdicts()
    report = {"rater": RATER, "second_sheet": {"rows": len(shared), "identical_rows": identical,
                                               "independent": False}}
    for part in ("Q&A", "Reflection"):
        keys = sorted(k for k in rated if rated[k]["part"] == part)
        verdicts = Counter(rated[k]["verdict"] for k in keys)
        entry = {"n": len(keys), "verdicts": dict(verdicts),
                 "correct_share": round(verdicts["correct"] / len(keys), 3) if keys else None,
                 "unsupported_share": round(sum(rated[k]["unsupported"] == "yes" for k in keys) / len(keys), 3)
                 if keys else None}
        if part == "Q&A":
            judged = [k for k in keys if k in judge]
            entry["judge_vs_rater"] = compare([(judge[k]["verdict"], rated[k]["verdict"]) for k in judged])
        report[part] = entry
    out = common.EVAL / "results" / "human_rating_single.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
