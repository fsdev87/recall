"""The verification spreadsheets (VERIFY_HOWTO.md). No API calls.

    python eval/scripts/make_verify_sheets.py

Writes into eval/datasets/verify/:
  mustafa.xlsx, aleena.xlsx      every gold label of your personas, one row per source line, flagged rows first
  overlap_mustafa.xlsx,          the blind overlap set (VERIFY.md section 1): the text and a dropdown per field,
  overlap_aleena.xlsx            no gold shown. Fill these BEFORE opening your main sheet.

It refuses to overwrite a sheet that already has answers in it, unless you pass --force.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common, verification

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

FLAGGED = PatternFill("solid", fgColor="FFF2CC")
HEAD = PatternFill("solid", fgColor="0E3531")
ANSWER = PatternFill("solid", fgColor="E8F4F2")
WRAP = Alignment(wrap_text=True, vertical="top")
ANSWER_COLUMNS = ["correct? (Y/N)", "fixed source line", "note"]
TEXT_LABEL = {"entries": "entry text", "questions": "question", "corrections": "what the user says",
              "screenshots": "title on the image"}
HELP = {
    "entries": "One row per gold line. Y if right. If N, write the corrected line in 'fixed source line', in the same format "
               "as 'source line' (or DELETE). On an 'entry' row, N means something is missing: write the missing line(s) "
               "there, separated by ;;",
    "questions": "Is the gold answer right for this persona's entries, and are the cited entries the right ones? If N, write "
                 "the corrected questions.txt line.",
    "corrections": "Is the target fact and the new value right? If N, write the corrected corrections.txt line.",
    "screenshots": "Open the image (eval/datasets/screenshots/images/<item>.png). Are title, date, time and venue right? "
                   "If N, write the corrected screenshots_source.txt line.",
}


def has_answers(path: Path) -> bool:
    if not path.exists():
        return False
    book = load_workbook(path, read_only=True)
    for sheet in book.worksheets:
        header = [cell.value for cell in next(sheet.iter_rows(max_row=1))]
        if "correct? (Y/N)" in header:
            column = header.index("correct? (Y/N)")
            if any(row[column] not in (None, "") for row in sheet.iter_rows(min_row=2, values_only=True)):
                return True
        if "label" in header:
            column = header.index("label")
            if any(row[column] not in (None, "") for row in sheet.iter_rows(min_row=2, values_only=True)):
                return True
    return False


def style_header(sheet, widths: dict[str, int]) -> None:
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[cell.column_letter].width = widths.get(cell.value, 14)
    sheet.freeze_panes = "D2"
    sheet.auto_filter.ref = sheet.dimensions


def main_sheet(book: Workbook, name: str, rows: list) -> None:
    sheet = book.create_sheet(name.capitalize())
    keys = []
    for row in rows:
        keys += [key for key in row.fields if not key.startswith("_") and key not in keys]
    header = ["flagged", "why flagged", "item", "persona", "kind", TEXT_LABEL[name], *keys, "source", "source line",
              *ANSWER_COLUMNS]
    sheet.append(header)
    for row in sorted(rows, key=lambda r: (not r.flags, r.file, r.line)):
        values = [field_text(row.fields.get(key)) for key in keys]
        sheet.append(["FLAG" if row.flags else "", " | ".join(row.flags), row.item, row.persona, row.kind, row.text,
                      *values, row.where, row.source, "", "", ""])
        number = sheet.max_row
        for cell in sheet[number]:
            cell.alignment = WRAP
            if row.flags:
                cell.fill = FLAGGED
        for column in range(len(header) - 2, len(header) + 1):
            sheet.cell(number, column).fill = ANSWER
    yes_no = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    answer_column = sheet.cell(1, len(header) - 2).column_letter
    yes_no.add(f"{answer_column}2:{answer_column}{max(sheet.max_row, 2)}")
    sheet.add_data_validation(yes_no)
    widths = {"why flagged": 40, TEXT_LABEL[name]: 60, "source line": 55, "fixed source line": 55, "note": 30,
              "description": 28, "people": 22, "names": 30, "gold answer": 40, "check": 30, "date phrase": 18}
    style_header(sheet, widths)
    note = book["How to use"]
    note.append([name.capitalize(), HELP[name]])


def field_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def person_book(person: str, found: list, out: Path) -> int:
    personas = verification.OWNERS[person]
    book = Workbook()
    intro = book.active
    intro.title = "How to use"
    intro.append(["Sheet", "What to do"])
    intro.append(["All", f"Your personas: {', '.join(personas)}. Yellow rows were flagged by audit_labels.py: check those "
                          "first, but check every row. Read eval/datasets/VERIFY.md for what each field means. Then run "
                          "python eval/scripts/apply_verification.py (or let the daily run do it)."])
    total = 0
    for name in ("entries", "questions", "corrections", "screenshots"):
        rows = [row for row in found if row.sheet == name and row.persona in personas]
        if rows:
            main_sheet(book, name, rows)
            total += len(rows)
    intro.column_dimensions["A"].width, intro.column_dimensions["B"].width = 14, 120
    for row in intro.iter_rows():
        for cell in row:
            cell.alignment = WRAP
    book.save(out)
    return total


def overlap_book(person: str, out: Path) -> int:
    """The blind set: the same items and fields as labels_<person>.csv, with the text and a dropdown, no gold."""
    texts = {e["id"]: (e["text"], e["recorded_at"][:16].replace("T", " ")) for e in common.load("extraction")}
    texts |= {q["id"]: (q["question"], q["asked_at"][:16].replace("T", " ")) for q in common.load("qa")}
    with (verification.VERIFY / f"labels_{person}.csv").open(encoding="utf-8-sig", newline="") as handle:
        items = list(csv.DictReader(handle))
    book = Workbook()
    sheet = book.active
    sheet.title = "Overlap"
    sheet.append(["item_id", "recorded or asked", "text", "field", "allowed", "label"])
    for item in items:
        text, when = texts.get(item["item_id"], ("", ""))
        sheet.append([item["item_id"], when, text, item["field"], item["allowed"], item.get("label") or ""])
        number = sheet.max_row
        for cell in sheet[number]:
            cell.alignment = WRAP
        sheet.cell(number, 6).fill = ANSWER
        choices = item["allowed"].split("|")
        if "YYYY-MM-DD" not in item["allowed"] and len(",".join(choices)) < 250:
            check = DataValidation(type="list", formula1='"' + ",".join(choices) + '"', allow_blank=True)
            check.add(f"F{number}")
            sheet.add_data_validation(check)
    style_header(sheet, {"text": 70, "field": 22, "allowed": 30, "label": 18, "recorded or asked": 16})
    sheet.freeze_panes = "D2"
    book.save(out)
    return len(items)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="overwrite sheets that already have answers")
    args = parser.parse_args()
    found = verification.rows()
    folder = verification.VERIFY
    for person in verification.OWNERS:
        for path, make in ((folder / f"{person}.xlsx", lambda p, who=person: person_book(who, found, p)),
                           (folder / f"overlap_{person}.xlsx", lambda p, who=person: overlap_book(who, p))):
            if has_answers(path) and not args.force:
                print(f"kept {path.name}: it already has answers (use --force to replace it)")
                continue
            print(f"wrote {path.name}: {make(path)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
