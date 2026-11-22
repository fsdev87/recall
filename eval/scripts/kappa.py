"""Cohen's kappa for the 20% double-labelled set (SPEC 11).

    python eval/scripts/kappa.py [labels_a.csv labels_b.csv]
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
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {
            (row["item_id"], row["field"]): row["label"].strip().casefold()
            for row in csv.DictReader(handle)
            if (row.get("label") or "").strip()
        }


def main() -> int:
    args = [Path(arg) for arg in sys.argv[1:]] or [FOLDER / "labels_mustafa.csv", FOLDER / "labels_aleena.csv"]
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
