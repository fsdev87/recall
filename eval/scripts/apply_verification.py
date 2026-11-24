"""Apply the fixes people typed into the verification sheets, rebuild the datasets and regrade (no API calls).

    python eval/scripts/apply_verification.py              # mustafa.xlsx and aleena.xlsx, then rescore
    python eval/scripts/apply_verification.py --no-rescore # stop after build.py
    python eval/scripts/apply_verification.py --check      # only report progress, change nothing

A row counts when "correct? (Y/N)" is N and "fixed source line" is filled. The source line is changed in
eval/generate/, then build.py rebuilds the datasets and checks them. If build.py refuses (a typo, a date that does
not match its rule), every source file is put back as it was and the error is shown. Applied fixes are recorded in
eval/datasets/verify/applied.jsonl, so running this again (the daily run does) applies nothing twice.
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common, verification

from openpyxl import load_workbook

SHEETS = ("Entries", "Questions", "Corrections", "Screenshots")


def read(person: str) -> tuple[list[dict], dict]:
    path = verification.VERIFY / f"{person}.xlsx"
    progress = {"rows": 0, "answered": 0, "N": 0, "N without a fix": []}
    fixes = []
    if not path.exists():
        return fixes, progress
    book = load_workbook(path, read_only=True)
    for name in SHEETS:
        if name not in book.sheetnames:
            continue
        rows = book[name].iter_rows(values_only=True)
        header = list(next(rows))
        at = {column: header.index(column) for column in ("item", "kind", "source", "source line", "correct? (Y/N)",
                                                          "fixed source line")}
        for values in rows:
            if not values or values[at["item"]] is None:
                continue
            progress["rows"] += 1
            answer = str(values[at["correct? (Y/N)"]] or "").strip().upper()
            if not answer:
                continue
            progress["answered"] += 1
            if answer != "N":
                continue
            progress["N"] += 1
            fixed = str(values[at["fixed source line"]] or "").strip()
            if not fixed:
                progress["N without a fix"].append(values[at["item"]])
                continue
            file, _, line = str(values[at["source"]]).rpartition(":")
            fixes.append({"file": file, "line": int(line), "item": values[at["item"]], "kind": values[at["kind"]],
                          "source": values[at["source line"]], "fixed": fixed})
    return fixes, progress


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-rescore", action="store_true")
    parser.add_argument("--check", action="store_true", help="report progress only")
    args = parser.parse_args()

    fixes = []
    for person in verification.OWNERS:
        found, progress = read(person)
        fixes += found
        left = progress["rows"] - progress["answered"]
        print(f"{person}: {progress['answered']} of {progress['rows']} rows answered ({left} left), {progress['N']} marked N"
              + (f"; N without a fix (discuss these): {', '.join(map(str, progress['N without a fix']))}"
                 if progress["N without a fix"] else ""))
    todo = verification.pending(fixes)
    print(f"{len(todo)} new fix(es) to apply" + (f", {len(fixes) - len(todo)} applied before" if fixes else ""))
    if args.check or not todo:
        return 0

    sources = {path: path.read_text(encoding="utf-8") for path in verification.GENERATE.glob("*.txt")}
    for line in verification.apply_fixes(todo):
        print(f"  {line}")
    built = subprocess.run([sys.executable, str(verification.GENERATE / "build.py")], cwd=common.ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    if built.returncode:
        for path, text in sources.items():
            path.write_text(text, encoding="utf-8", newline="\n")
        print("build.py refused the fixed sources, so nothing was changed. Its message:")
        print((built.stdout + built.stderr).strip()[-1500:])
        return 1
    verification.record_applied(todo)
    print("build.py accepted the fixes; the datasets are rebuilt")
    if args.no_rescore:
        return 0
    return subprocess.run([sys.executable, str(common.EVAL / "scripts" / "rescore.py")], cwd=common.ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
