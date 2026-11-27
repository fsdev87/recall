"""Build eval/slides/eval_results.pptx from the newest saved evaluation runs.

    python eval/slides/make_slides.py

Every number comes from eval/results/*.json, so rerun this after any evaluation.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from evallib import analysis, common
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

import charts

DARK, OURS, AMBER = RGBColor(0x0E, 0x35, 0x31), RGBColor(0x05, 0x8C, 0x7E), RGBColor(0xD9, 0x7A, 0x1E)
INK, MUTED, TINT = RGBColor(0x22, 0x30, 0x2E), RGBColor(0x5B, 0x68, 0x66), RGBColor(0xEC, 0xF4, 0xF2)
WHITE, PALE = RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0xB9, 0xD8, 0xD3)
HEAD, BODY = "Cambria", "Calibri"


def pct(value, digits: int = 0) -> str:
    if isinstance(value, dict):
        value = value.get("rate")
    return "n/a" if value is None else f"{value * 100:.{digits}f}%"


def of(value: dict) -> str:
    return f"{value['correct']}/{value['n']}"


INTERIM: set[str] = set()  # components shown with the fallback model's numbers
SIZE = {"extraction": 100, "reminders": 100, "qa": 100, "screenshots": 50, "corrections": 25}


def scope(component: str, raw: dict) -> str:
    """How far to trust a number. Printed next to it, never only in the notes."""
    record = raw.get(component) or {}
    if not record.get("systems"):
        return "not run yet"
    if component in INTERIM:
        return f"interim: {record['models']['llm']}, n={record['n']}"
    if record.get("status") != "ok":
        # Q&A's n is the question set. What was answered is in the first system's accuracy.
        done = next(iter(record["systems"].values())).get("accuracy", {}).get("n", record["n"])
        return f"partial: n={done} of {SIZE.get(component, '?')}"
    return f"n={record['n']}"


class Deck:
    def __init__(self):
        self.file = Presentation()
        self.file.slide_width, self.file.slide_height = Inches(13.333), Inches(7.5)
        self.number = 0

    def slide(self, title: str | None = None, message: str = "", dark: bool = False):
        self.number += 1
        page = self.file.slides.add_slide(self.file.slide_layouts[5 if title else 6])  # 5 = title only
        page.background.fill.solid()
        page.background.fill.fore_color.rgb = DARK if dark else WHITE
        if title:
            heading = page.shapes.title
            heading.left, heading.top, heading.width, heading.height = Inches(0.6), Inches(0.35), Inches(12.1), Inches(0.8)
            frame = heading.text_frame
            frame.margin_left = frame.margin_right = 0
            frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = frame.paragraphs[0]
            paragraph.alignment = PP_ALIGN.LEFT
            run = paragraph.add_run()
            run.text = title
            style(run, 36, WHITE if dark else INK, bold=True, font=HEAD)
            if message:
                self.text(page, message, 0.6, 1.17, 12.1, 0.5, 18, PALE if dark else OURS, italic=True)
        if self.number > 1:
            self.text(page, str(self.number), 12.3, 6.95, 0.5, 0.3, 11, PALE if dark else MUTED, align=PP_ALIGN.RIGHT)
        return page

    def text(self, page, value, x, y, w, h, size=15, colour=INK, *, bold=False, italic=False,
             align=PP_ALIGN.LEFT, font=BODY, anchor=MSO_ANCHOR.TOP, space=0):
        box = page.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        frame = box.text_frame
        frame.word_wrap = True
        frame.vertical_anchor = anchor
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        for index, line in enumerate(value if isinstance(value, list) else [value]):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            paragraph.alignment = align
            paragraph.space_after = Pt(space)
            parts = line if isinstance(line, tuple) else (("", line),)
            for strong, plain in [parts] if isinstance(line, tuple) else parts:
                if strong:
                    run = paragraph.add_run()
                    run.text = strong
                    style(run, size, colour, bold=True, italic=italic, font=font)
                run = paragraph.add_run()
                run.text = plain
                style(run, size, colour, bold=bold, italic=italic, font=font)
        return box

    def card(self, page, x, y, w, h, fill=TINT):
        shape = page.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shape.adjustments[0] = min(0.09, 0.12 / min(w, h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def stat(self, page, big, label, x, y, w, h, fill=TINT, colour=OURS, ink=INK):
        self.card(page, x, y, w, h, fill)
        size = 34 if len(big) <= 6 or w > 3.2 else 24
        self.text(page, big, x + 0.1, y + 0.1, w - 0.2, h * 0.52, size, colour, bold=True, font=HEAD,
                  align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        self.text(page, label, x + 0.15, y + h * 0.6, w - 0.3, h * 0.38, 14, ink, align=PP_ALIGN.CENTER)

    def picture(self, page, path: Path, x, y, w, description: str):
        shape = page.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w))
        shape._element.nvPicPr.cNvPr.set("descr", description)

    def table(self, page, header, rows, x, y, w, widths, height=0.4, size=14):
        shape = page.shapes.add_table(len(rows) + 1, len(header), Inches(x), Inches(y), Inches(w),
                                      Inches(height * (len(rows) + 1)))
        grid = shape.table
        for index, share in enumerate(widths):
            grid.columns[index].width = Inches(w * share / sum(widths))
        for r, row in enumerate([header, *rows]):
            for c, value in enumerate(row):
                cell = grid.cell(r, c)
                cell.fill.solid()
                cell.fill.fore_color.rgb = DARK if r == 0 else (TINT if r % 2 == 0 else WHITE)
                cell.margin_left = cell.margin_right = Inches(0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.text_frame.word_wrap = True
                run = cell.text_frame.paragraphs[0].add_run()
                run.text = str(value)
                style(run, size, WHITE if r == 0 else INK, bold=r == 0)

    def notes(self, page, text: str):
        page.notes_slide.notes_text_frame.text = text


def style(run, size, colour, bold=False, italic=False, font=BODY):
    run.font.size, run.font.bold, run.font.italic, run.font.name = Pt(size), bold, italic, font
    run.font.color.rgb = colour


# ---------- The slides ----------


def title_slide(deck: Deck, r: dict, raw: dict):
    page = deck.slide(dark=True)
    deck.text(page, "Recall", 0.8, 1.2, 8, 1.1, 66, WHITE, bold=True, font=HEAD)
    deck.text(page, "The product, the live demo and its evaluation", 0.8, 2.4, 11, 0.6, 26, PALE)
    deck.text(page, "AI proposes, code decides, the user confirms", 0.8, 3.05, 11, 0.5, 18, WHITE, italic=True)
    stats = [
        (f"{r['extraction']['few_shot']['micro']['f1']:.2f}", f"extraction F1 ({scope('extraction', raw)})"),
        (pct(r["dates"]["ours"]["overall"]["accuracy"]), f"dates resolved right ({scope('dates', raw)})"),
        (pct(r["identity"]["ours"]["overall"]["incorrect_merge_rate"]), f"wrong merges of people ({scope('identity', raw)})"),
        (str(r["reminders"]["end_to_end"]["events_created_without_approval"]), "calendar writes without approval"),
    ]
    for index, (big, label) in enumerate(stats):
        deck.stat(page, big, label, 0.8 + index * 3.0, 4.3, 2.75, 1.5, RGBColor(0x17, 0x47, 0x42), WHITE, PALE)
    deck.text(page, "Aleena Babar (23I-0628)  ·  Mustafa Faraz (23I-0631)  ·  AI-4009 Generative AI",
              0.8, 6.3, 11.5, 0.4, 14, PALE)
    warning = "Labels made and checked by AI (two model families), no human labels"
    if INTERIM or any((raw.get(name) or {}).get("status") != "ok" for name in SIZE):
        warning += "  ·  some runs are partial or interim, each slide says which"
    deck.text(page, warning, 0.8, 6.75, 11.5, 0.4, 14, AMBER, bold=True)


def product(deck: Deck):
    """What Recall is and how it is built, so the deck also opens the live demo (docs/DEMO.md)."""
    page = deck.slide("Recall: say it once, it remembers", "A personal memory that asks before it saves")
    deck.text(page, [
        ("Capture  ", "voice, text, or a screenshot of a poster"),
        ("Review  ", "nothing is saved until you confirm"),
        ("Remember  ", "people, events, promises, wishes, birthdays, each linked to its words"),
        ("Ask  ", "answers from SQL tools or search, always with sources"),
        ("Act  ", "calendar reminders only after you approve"),
    ], 0.6, 1.8, 5.5, 3.0, 15, space=7)
    rows = [("AI proposes", "transcribe, extract, read, route"),
            ("Code decides", "dates, people, counts, conflicts, calendar"),
            ("You confirm", "entries, names, corrections, reminders")]
    for index, (head, detail) in enumerate(rows):
        y = 4.75 + index * 0.68
        deck.card(page, 0.6, y, 5.5, 0.58)
        deck.text(page, [(f"{head}:  ", detail)], 0.78, y + 0.15, 5.2, 0.35, 14)
    diagram = common.ROOT / "docs" / "proposal" / "diagrams" / "architecture.png"
    deck.picture(page, diagram, 6.4, 1.8, 6.5, "Architecture: Next.js on Vercel calls the FastAPI backend on Render; "
                 "capture and extraction, dates, identity and the commit service store versioned facts in Supabase "
                 "Postgres; the Q&A agent uses read-only tools and hybrid search; the calendar is called only from approve")
    deck.text(page, "Live: recall-six-pearl.vercel.app  ·  Next.js, FastAPI, Supabase Postgres + pgvector, Gemini, "
              "Groq Whisper, Google Calendar", 0.6, 6.95, 11.5, 0.35, 12, MUTED, italic=True)
    deck.notes(page, "Open the live app after this slide: docs/DEMO.md has the script.")


def agreement_line() -> str:
    path = common.RESULTS / "label_agreement.json"
    if not path.exists():
        return "gpt-oss-120b on Groq checks every label; Claude adjudicates; blind 20% overlap gives kappa"
    found = json.loads(path.read_text(encoding="utf-8"))
    return (f"gpt-oss-120b on Groq checked every label; on a strict second look Claude changed 3 and marked 8 "
            f"ambiguous; blind 20% overlap: kappa {found['pooled_kappa']:.2f} between the two AI annotators")


def test_sets(deck: Deck, r: dict):
    stats = json.loads((common.DATA / "stats.json").read_text(encoding="utf-8"))
    entries, qa = stats["extraction"], stats["qa"]
    page = deck.slide("Six test sets, made by AI", "Gold labels were written first, the texts from them; speech is public FLEURS")
    answerless = qa["type"]["unanswerable"] + qa["type"]["partial"]
    cards = [
        ("8 personas", "same-name pairs, nicknames, honorifics, one empty anchor each"),
        (f"{entries['test']} + {entries['dev']} entries", f"{entries['language']['mixed']} mixed Urdu, "
         f"{entries['date_phrases']} date phrases, {entries['zero_fact_entries']} with no facts"),
        ("50 speech clips", "real read speech from Google FLEURS: 25 English, 25 Urdu. Not recorded by us"),
        (f"{stats['screenshots']['test']} screenshots", "posters, invitations, tickets, recipes, notes, others. Some degraded"),
        (f"{qa['test']} + {qa['dev']} questions", f"{answerless} unanswerable or partial, plus conflict and injection"),
        (f"{stats['corrections']['test']} corrections", "dates, times, states and modality, some in Roman Urdu"),
    ]
    for index, (head, detail) in enumerate(cards):
        x, y = 0.6 + (index % 3) * 4.1, 1.95 + (index // 3) * 1.6
        deck.card(page, x, y, 3.8, 1.35)
        deck.text(page, head, x + 0.22, y + 0.15, 3.4, 0.45, 22, OURS, bold=True, font=HEAD)
        deck.text(page, detail, x + 0.22, y + 0.66, 3.4, 0.65, 14)
    steps = [
        ("1  Built: ", "gold first, with a rule for every date"),
        ("2  Checked in code: ", "dates, counts, last-seen and spans, by a calculator that shares no code with the app"),
        ("3  Split: ", "dev is a ninth persona and is never scored"),
        ("4  Checked by a second AI: ", agreement_line()),
    ]
    deck.text(page, steps, 0.6, 5.25, 12.1, 1.7, 16, space=6)
    deck.notes(page, "All texts and labels were generated by Claude (Claude Code). A different model family (gpt-oss-120b "
               "on Groq) checked every label, Claude adjudicated the disagreements (eval/datasets/VERIFICATION_LOG.md), "
               "and kappa on a blind overlap is agreement between two AI annotators. No person labelled any data. "
               "A strict second look at the 84 disagreements (27 November) changed 3 event types and marked 8 labels "
               "ambiguous; those accept either reading, which raises the scores slightly, so results.md also shows "
               "the strict numbers (event type 85.1% instead of 87.8%, dates 96.4% instead of 97.8%).")


def extraction(deck: Deck, r: dict, raw: dict):
    few, zero = r["extraction"]["few_shot"], r["extraction"]["zero_shot"]
    gain = (few["micro"]["f1"] - zero["micro"]["f1"]) * 100
    verdict = "examples help" if gain >= 3 else "examples help a little" if gain >= 1 else "examples make little difference" if gain > -1 else "examples hurt"
    page = deck.slide("Extraction reads messy entries",
                      f"F1 {few['micro']['f1']:.2f} few-shot vs {zero['micro']['f1']:.2f} zero-shot, {verdict} "
                      f"({scope('extraction', raw)})")
    kinds = list(few["by_type"])
    short = {"important_dates": "dates", "status_updates": "updates", "commitments": "promises"}
    path = charts.grouped(
        "extraction", "F1 by fact type",
        [short.get(k, k) for k in kinds],
        [("zero-shot (baseline)", [zero["by_type"][k]["f1"] for k in kinds], charts.BASELINE),
         ("few-shot (ours)", [few["by_type"][k]["f1"] for k in kinds], charts.OURS)],
        (8.4, 4.8),
    )
    deck.picture(page, path, 0.4, 1.8, 8.5, "Extraction F1 by fact type, zero-shot against few-shot")
    rows = [
        (pct(few["modality_accuracy"]), "modality (certainty) right"),
        (pct(few["direction_accuracy"]), "who owes whom right"),
        (pct(few["schema_valid_after_retry"]), "schema-valid after one retry"),
    ]
    for index, (big, label) in enumerate(rows):
        deck.stat(page, big, label, 9.3, 1.95 + index * 1.6, 3.4, 1.4)
    deck.text(page, "Read with care: the same AI wrote the prompt and the test texts, so this is an upper bound.",
              0.6, 6.75, 11.5, 0.4, 13, MUTED, italic=True)


def dates_and_identity(deck: Deck, r: dict, raw: dict):
    ours, plain = r["dates"]["ours"], r["dates"]["dateparser_only"]
    mine, exact = r["identity"]["ours"]["overall"], r["identity"]["exact_match_only"]["overall"]
    page = deck.slide("Code decides dates and identity",
                      f"Dates {pct(ours['overall']['accuracy'])} vs {pct(plain['overall']['accuracy'])} for dateparser. "
                      f"We ask the user on {pct(mine['ambiguous_escalated'])} of ambiguous names")
    path = charts.grouped(
        "dates", "Date resolution",
        ["all phrases", "English", "Roman Urdu"],
        [("dateparser alone", [plain["overall"]["accuracy"], plain["by_language"]["english"]["accuracy"],
                               plain["by_language"]["roman_urdu"]["accuracy"]], charts.BASELINE),
         ("+ our rules", [ours["overall"]["accuracy"], ours["by_language"]["english"]["accuracy"],
                          ours["by_language"]["roman_urdu"]["accuracy"]], charts.OURS)],
        (6, 4.2),
    )
    deck.picture(page, path, 0.4, 1.8, 6.2, "Date accuracy, dateparser alone against our rules")
    path = charts.grouped(
        "identity", "Identity resolution",
        ["precision", "recall", "F1", "ambiguous\nasked", "right or\nrightly asked"],
        [(name, [v["precision"], v["recall"], v["f1"], v["ambiguous_escalated"], v["correct_or_rightly_asked"]], colour)
         for name, v, colour in (("exact match only", exact, charts.BASELINE), ("ours", mine, charts.OURS))],
        (6, 4.2),
    )
    deck.picture(page, path, 6.75, 1.8, 6.2, "Identity resolution, exact match against ours")
    deck.text(
        page,
        f"False resolution of unclear dates: {pct(ours['overall']['false_resolution_rate'])}.   "
        f"Wrong merges: {pct(mine['incorrect_merge_rate'], 1)} ours, {pct(exact['incorrect_merge_rate'], 1)} exact match.   "
        f"Exact match wins recall and F1 because it never asks. We ask on {pct(mine['escalation_rate'])} of mentions.",
        0.6, 6.35, 12.1, 0.6, 15,
    )


def qa(deck: Deck, r: dict, raw: dict):
    if "agent" not in r["qa"]:
        page = deck.slide("Questions: waiting for quota", scope("qa", raw))
        deck.text(page, "Run eval/scripts/run_eval.py after the daily reset.", 0.6, 2.2, 11, 0.5, 16)
        return
    modes = {k: v for k, v in r["qa"].items() if v}
    agent = modes["agent"]
    others = ", ".join(
        f"{pct(modes[m]['accuracy'])} {name}" for m, name in (("sql_only", "SQL only"), ("rag_only", "RAG only")) if m in modes
    )
    title = "Questions need both SQL and search" if others else "Questions: the agent so far"
    message = f"Agent {pct(agent['accuracy'])}" + (f", against {others}" if others else "")
    page = deck.slide(title, f"{message} ({scope('qa', raw)})")
    kinds = [k for k, v in agent["accuracy_by_type"].items() if v["n"]]
    series = [
        (name, [modes[m]["accuracy_by_type"][k]["rate"] for k in kinds], colour)
        for m, name, colour in (
            ("sql_only", "SQL only", charts.BASELINE),
            ("rag_only", "RAG only", charts.SECOND_BASELINE),
            ("agent", "agent (ours)", charts.OURS),
        )
        if m in modes
    ]
    short = {"unanswerable": "no answer\nexists"}
    path = charts.grouped("qa", "Accuracy by question type", [short.get(k, k) for k in kinds], series, (8.8, 4.8))
    deck.picture(page, path, 0.3, 1.8, 8.9, "Q&A accuracy by question type for the three modes")
    cited = agent["citations"]
    rows = [
        (pct(agent["router_accuracy"]), "router picks the expected route"),
        (f"{pct(cited['precision'])} / {pct(cited['recall'])}", "citation precision / recall"),
        (pct(agent["hallucination_rate_unanswerable"]), "hallucination on unanswerable"),
    ]
    if not others:
        waiting = "SQL-only and RAG-only baselines wait for quota."
        if "fuzzy" not in agent["accuracy_by_type"]:
            waiting = "SQL-only and RAG-only baselines and judged types (fuzzy, partial, injection) wait for quota."
        deck.text(page, waiting,
                  0.6, 6.75, 11.5, 0.4, 13, MUTED, italic=True)
    for index, (big, label) in enumerate(rows):
        deck.stat(page, big, label, 9.4, 1.95 + index * 1.6, 3.4, 1.4)


def screenshots_and_actions(deck: Deck, r: dict, raw: dict):
    shots, reminders = r["screenshots"], r["reminders"]["end_to_end"]
    fix = r["corrections"].get("agent")
    page = deck.slide("Screenshots, reminders, corrections",
                      "The numbers that must be zero: unapproved writes and duplicates")
    notes = [f"{label}: {scope(name, raw)}" for label, name in (
        ("Screenshots", "screenshots"), ("reminders", "reminders"), ("corrections", "corrections"))]
    deck.text(page, "   ·   ".join(notes), 0.6, 6.8, 11.6, 0.4, 13, MUTED, italic=True)
    fields = ["title", "date", "time", "venue"]
    series = [
        (name, [shots[key]["category_accuracy"]["rate"], *(shots[key]["field_accuracy"][f]["rate"] for f in fields)], colour)
        for key, name, colour in (("ocr_llm", "OCR + LLM", charts.BASELINE), ("vlm", "vision model (ours)", charts.OURS))
        if key in shots
    ]
    if series:
        path = charts.grouped("screenshots", "Screenshot accuracy", ["category", *fields], series, (6.6, 4.5))
        deck.picture(page, path, 0.4, 1.85, 6.8, "Screenshot accuracy, OCR with LLM against the vision model")
    found = reminders["suggestions"]
    tiles = [
        (str(reminders["events_created_without_approval"]), "events without approval"),
        (str(reminders["duplicate_events"]), "duplicate events"),
        (f"{reminders['missed_commitments']}/{reminders['commitments']}", "commitments missed"),
        (f"{pct(found['precision'])} / {pct(found['recall'])}", "suggestion P / R"),
    ]
    if fix:
        tiles += [(of(fix["correct_target_rate"]), "corrections: right fact"),
                  (str(fix["duplicates_created"]), "corrections: duplicates")]
    for index, (big, label) in enumerate(tiles):
        deck.stat(page, big, label, 7.55 + (index % 2) * 2.7, 1.95 + (index // 2) * 1.65, 2.5, 1.45)


def comparison(deck: Deck, r: dict, raw: dict):
    page = deck.slide("Every baseline against ours", "One line each, including where the baseline wins")
    rows = []

    def add(name, metric, base, ours, better, same, worse, higher=True, show=pct):
        if base is None or ours is None:
            rows.append([name, metric, "n/a", "n/a", "not measured"])
            return
        gap = (ours - base) if higher else (base - ours)
        meaning = better if gap > 0.01 else worse if gap < -0.01 else same
        rows.append([name, metric, show(base), show(ours), meaning])

    heard = r.get("transcription") or {}
    if heard:
        base, ours = heard["whisper-large-v3-turbo"]["overall"]["wer"], heard["whisper-large-v3"]["overall"]["wer"]
        add("Transcription", "WER (lower is better)", base, ours, "v3 is worth its higher price",
            "same quality, turbo would be cheaper", "turbo is better and cheaper, switch", higher=False)
    else:
        rows.append(["Transcription", "WER", "pending", "pending", "run eval/scripts/fetch_fleurs.py, then the eval"])
    two = lambda value: f"{value:.2f}"
    add("Extraction", "F1", r["extraction"]["zero_shot"]["micro"]["f1"], r["extraction"]["few_shot"]["micro"]["f1"],
        "small gain, mostly status updates", "the rules carry it, examples add little", "examples mislead, trim them",
        show=two)
    add("Dates", "accuracy", r["dates"]["dateparser_only"]["overall"]["accuracy"],
        r["dates"]["ours"]["overall"]["accuracy"], "rules add Urdu, anchors, weekdays", "rules add little",
        "rules misfire")
    add("Identity", "right or rightly asked",
        r["identity"]["exact_match_only"]["overall"]["correct_or_rightly_asked"],
        r["identity"]["ours"]["overall"]["correct_or_rightly_asked"],
        "a little better, and no silent merges", "same accuracy, but we ask when unsure", "we ask more than we need to")
    add("Identity", "F1 (a question counts as a miss)", r["identity"]["exact_match_only"]["overall"]["f1"],
        r["identity"]["ours"]["overall"]["f1"], "decides more on its own", "no difference",
        "the price of zero wrong merges", show=two)
    modes = r["qa"]
    for key, name in (("sql_only", "Q&A: SQL only"), ("rag_only", "Q&A: RAG only")):
        if key not in modes or "agent" not in modes:
            rows.append([name, "accuracy", "pending", "pending", "waits for quota"])
        else:
            add(name, "accuracy", modes[key]["accuracy"]["rate"], modes["agent"]["accuracy"]["rate"],
                "search answers the fuzzy questions" if key == "sql_only" else "SQL does counts and dates",
                "routing adds little here", "routing costs accuracy")
    if not {"vlm", "ocr_llm"} <= r["screenshots"].keys():
        rows.append(["Screenshots", "all fields right", "pending", "pending", "waits for quota"])
    else:
        add("Screenshots", "all fields right", r["screenshots"]["ocr_llm"]["all_fields_right"]["rate"],
            r["screenshots"]["vlm"]["all_fields_right"]["rate"], "vision slightly ahead, OCR a close fallback",
            "OCR is a viable fallback", "OCR + LLM is better here")
    for row in rows:
        key = row[0].split(":")[0].lower().replace("q&a", "qa")
        if key in INTERIM and row[2] != "pending":
            row[0] += " (interim)"
        elif key in SIZE and row[2] != "pending" and (raw.get(key) or {}).get("status") != "ok":
            row[0] += " (partial)"
    deck.table(page, ["component", "metric", "baseline", "ours", "what it means"], rows, 0.6, 1.85, 12.1,
               [2.4, 3.0, 1.1, 1.1, 4.2], height=0.5, size=14)


def error_analysis(deck: Deck, raw: dict):
    groups = []
    for name, record in raw.items():
        if record and record.get("failures") and name != "transcription":
            explained = analysis.explain(name, record["failures"])
            groups += [(name, *group) for group in analysis.grouped(name, explained)]
    groups.sort(key=lambda row: -row[2])
    top, total = groups[:8], sum(row[2] for row in groups)
    page = deck.slide("Where our system fails",
                      f"{sum(row[2] for row in top)} of {total} failures fall into these {len(top)} causes")
    label = lambda name: f"{name} (interim)" if name in INTERIM else name
    deck.table(page, ["component", "cause", "count", "planned fix"], [[label(g[0]), g[1], g[2], g[3]] for g in top],
               0.6, 1.85, 12.1, [1.5, 4.5, 0.8, 5.3], height=0.53, size=14)
    deck.notes(page, "Every failure is listed with its cause and fix in eval/results/failures_<component>.csv.")


def system(deck: Deck, r: dict, raw: dict):
    functional = r.get("functional")
    page = deck.slide("Latency, cost and reliability", "Per request, without rate-limit waiting")
    wanted = [("transcription", "whisper-large-v3", "Transcription"), ("extraction", "few_shot", "Extraction"),
              ("screenshots", "vlm", "Screenshot"), ("qa", "agent", "Question"),
              ("corrections", "agent", "Correction"), ("reminders", "end_to_end", "Capture + commit")]
    rows, costs = [], []
    for component, name, label in wanted:
        found = (r.get(component) or {}).get(name)
        if not found or found["performance"]["latency_p50_ms"] is None:
            continue
        perf = found["performance"]
        label += " *" if component in INTERIM else ""
        rows.append((label, perf["latency_p50_ms"] / 1000, perf["latency_p95_ms"] / 1000))
        costs.append([label, f"${perf['cost_per_request_usd']:.4f}", pct(perf["failure_rate"])])
    path = charts.latency("latency", "Latency, p50 and p95", rows, (6.6, 4.3))
    deck.picture(page, path, 0.4, 1.8, 6.8, "Latency p50 and p95 per pipeline")
    deck.table(page, ["request", "cost", "failed"], costs, 7.6, 1.95, 5.1, [2.4, 1.4, 1.3])
    if functional:
        rate = functional["pass_rate"]
        deck.stat(page, of(rate), "functional API tests pass", 7.6, 5.15, 5.1, 1.4)
    note = "Tools ran from Pakistan against a Singapore database, so they are faster on Render."
    if INTERIM:
        note += "  * measured on the fallback model (interim)."
    deck.text(page, note, 0.6, 6.65, 11.6, 0.4, 12, MUTED, italic=True)


def limitations(deck: Deck, r: dict):
    page = deck.slide("Limitations and next steps for A4", dark=True)
    limits = [
        ("AI labels only. ", "Made and checked by two AI model families; no human labels."),
        ("Optimistic. ", "The same AI wrote the rules and the test texts."),
        ("Small sets. ", "One error moves a 16-question group by 6 points."),
        ("Synthetic screenshots. ", "Rendered from HTML, not real photos."),
        ("No login. ", "One demo user on a public API."),
        ("Cloud only. ", "Audio, text and images leave the device."),
    ]
    if not r.get("transcription"):
        limits.insert(2, ("No audio results yet. ", "The FLEURS run has not finished."))
    if INTERIM:
        limits.insert(2, ("Free quota: 500 calls a day. ", "Part of this is interim on the fallback model."))
        limits.pop()  # keep the card readable
    steps = [
        ("Human labels. ", "A human-labelled slice, and code-mixed speech for transcription."),
        ("Fix the top failure causes, ", "then test on fresh items."),
        ("Auth and per-user RLS, ", "Supabase Storage for files."),
        ("LLM hints for identity, ", "to ask less without merging."),
        ("Local mode. ", "faster-whisper, Qwen, local embeddings."),
        ("Weekly reflection email ", "from verified facts only."),
    ]
    for x, head, items in ((0.6, "Limitations", limits), (6.85, "Next steps", steps)):
        deck.card(page, x, 1.5, 5.9, 5.4, RGBColor(0x17, 0x47, 0x42))
        deck.text(page, head, x + 0.3, 1.7, 5.3, 0.5, 22, AMBER, bold=True, font=HEAD)
        deck.text(page, items, x + 0.3, 2.35, 5.3, 4.4, 15, WHITE, space=12)


def main() -> int:
    names = ("transcription", "extraction", "dates", "identity", "qa", "reminders", "screenshots", "corrections")
    raw = {name: common.latest(name) for name in names}
    for name in ("qa", "screenshots", "corrections"):
        if not (raw[name] or {}).get("systems"):
            found = common.latest(f"interim_{name}")
            if found and found.get("systems"):
                raw[name] = found
                INTERIM.add(name)
    results = {name: (record or {}).get("systems") or {} for name, record in raw.items()}
    results["functional"] = common.latest("functional")
    needed = {"extraction": "few_shot", "dates": "ours", "identity": "ours", "reminders": "end_to_end"}
    if missing := [name for name, key in needed.items() if key not in results[name]]:
        print("run the evaluation first, no results for:", ", ".join(missing))
        return 1

    deck = Deck()
    title_slide(deck, results, raw)
    product(deck)
    test_sets(deck, results)
    for make in (extraction, dates_and_identity, qa, screenshots_and_actions, comparison):
        make(deck, results, raw)
    error_analysis(deck, raw)
    system(deck, results, raw)
    limitations(deck, results)
    deck.file.core_properties.title = "Recall: product, demo and evaluation"
    out = HERE / "eval_results.pptx"
    deck.file.save(out)
    print(f"wrote {out.name}: {deck.number} slides")
    return 0


if __name__ == "__main__":
    sys.exit(main())
