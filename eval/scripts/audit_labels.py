"""Flag gold labels that look inconsistent, for the people verifying them (VERIFY_HOWTO.md). No API calls.

    python eval/scripts/audit_labels.py

Writes eval/datasets/verify/audit.csv (every row, flagged ones first, with the reasons) and prints a summary.
A flag is a hint, not a verdict: a person decides. make_verify_sheets.py puts the same flags in the sheets.
"""

import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common, verification


def main() -> int:
    found = verification.rows()
    out = verification.VERIFY / "audit.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["flagged", "sheet", "item", "persona", "owner", "kind", "reasons", "source"])
        for row in sorted(found, key=lambda r: (not r.flags, r.sheet, r.item)):
            writer.writerow(["yes" if row.flags else "", row.sheet, row.item, row.persona, verification.owner(row.persona) or "",
                             row.kind, " | ".join(row.flags), row.where])
    flagged = [row for row in found if row.flags]
    print(f"{len(found)} rows checked, {len(flagged)} flagged -> {out.relative_to(common.ROOT)}")
    for (sheet, who), n in sorted(Counter((r.sheet, verification.owner(r.persona)) for r in flagged).items()):
        print(f"  {sheet:12} {who or '-':8} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
