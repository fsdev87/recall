"""Cohen's kappa for the 20% double-labelled set (SPEC 11).

    python eval/scripts/kappa.py [first second]

Reads verify/overlap_mustafa.xlsx and overlap_aleena.xlsx (make_verify_sheets.py) when they exist, otherwise
verify/labels_mustafa.csv and labels_aleena.csv. Either file type can be passed by hand.
"""

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "datasets" / "verify"


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """(observed - chance agreement) / (1 - chance). None if chance agreement is already 1."""
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(first[label] * second[label] for label in first) / (n * n)
    return None if chance == 1 else (observed - chance) / (1 - chance)


def read(path: Path) -> dict[tuple[str, str], str]:
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook

        rows = load_workbook(path, read_only=True).active.iter_rows(values_only=True)
        header = list(next(rows))
        at = {name: header.index(name) for name in ("item_id", "field", "label")}
        return {
            (str(row[at["item_id"]]), str(row[at["field"]])): str(row[at["label"]]).strip().casefold()
            for row in rows
            if row and row[at["label"]] not in (None, "") and str(row[at["label"]]).strip()
        }
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {
            (row["item_id"], row["field"]): row["label"].strip().casefold()
            for row in csv.DictReader(handle)
            if (row.get("label") or "").strip()
        }


def main() -> int:
    sheets = [FOLDER / "overlap_mustafa.xlsx", FOLDER / "overlap_aleena.xlsx"]
    default = sheets if all(path.exists() for path in sheets) else [FOLDER / "labels_mustafa.csv", FOLDER / "labels_aleena.csv"]
    args = [Path(arg) for arg in sys.argv[1:]] or default
    if len(args) != 2:
        print(__doc__)
        return 2
    first, second = read(args[0]), read(args[1])
    shared = sorted(first.keys() & second.keys())
    if not shared:
        print("Nothing to compare yet: both label files must be filled in (see eval/datasets/VERIFY.md).")
        return 1
    if missing := len(first.keys() ^ second.keys()):
        print(f"warning: {missing} labels were filled in by only one person and are left out\n")

    by_field = defaultdict(list)
    for item, field in shared:
        by_field[field].append((first[item, field], second[item, field]))
    pooled = [(f"{field}:{a}", f"{field}:{b}") for field, pairs in by_field.items() for a, b in pairs]

    print(f"{'field':24}{'n':>5}{'agree':>8}{'kappa':>8}")
    for field, pairs in [*sorted(by_field.items()), ("ALL", pooled)]:
        value = kappa(pairs)
        agree = sum(a == b for a, b in pairs) / len(pairs)
        print(f"{field:24}{len(pairs):>5}{agree:>8.1%}{'n/a' if value is None else f'{value:.3f}':>8}")

    disagreements = [key for key in shared if first[key] != second[key]]
    print(f"\n{len(disagreements)} disagreement(s) to discuss")
    for item, field in disagreements:
        print(f"  {item} {field}: {first[item, field]} vs {second[item, field]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
