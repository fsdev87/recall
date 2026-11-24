"""Recording scripts, the verification checklist and the blind double-labelling files."""

import csv
import json
from collections import defaultdict
from pathlib import Path

OWNER = {f"p{n}": "Mustafa" if n <= 4 else "Aleena" for n in range(1, 9)}
NOISE = ["none", "none", "low", "high", "none", "low", "high", "low"]
WHERE = {
    "none": "a quiet room, door shut, phone 20 cm away",
    "low": "a room with a fan on or a TV low in the background",
    "high": "a busy cafeteria, a street, or a moving car (not while driving)",
}
HOW = {
    "rambling": "ramble: loose, unhurried, small hesitations",
    "rushed": "rush: fast, as if walking to class",
    "storytelling": "tell it as a story, with expression",
    "list": "read it as a list, pausing between items",
    "self_correcting": "correct yourself naturally where the text does",
}


def transcription(test: list[dict], data: Path) -> list[dict]:
    """60 entries: 36 English and 24 mixed, 30 per speaker, every persona and noise level."""
    chosen = []
    for language, wanted in (("en", 36), ("mixed", 24)):
        queues = defaultdict(list)
        for entry in test:
            if entry["language"] == language:
                queues[entry["persona"]].append(entry)
        picked = []
        while len(picked) < wanted:
            for persona in sorted(queues):
                if queues[persona] and len(picked) < wanted:
                    picked.append(queues[persona].pop(0))
        for index, entry in enumerate(picked):
            speaker = "mustafa" if index < wanted // 2 else "aleena"
            chosen.append((entry, speaker, NOISE[index % len(NOISE)]))
    chosen.sort(key=lambda row: row[0]["id"])

    records = [
        {
            "id": entry["id"],
            "persona": entry["persona"],
            "audio_path": f"eval/datasets/transcription/audio/{entry['id']}.webm",
            "reference": entry["text"],
            "language": entry["language"],
            "style": entry["style"],
            "noise": noise,
            "speaker": speaker,
        }
        for entry, speaker, noise in chosen
    ]
    folder = data / "transcription"
    folder.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
    (folder / "test.jsonl").write_text(body, encoding="utf-8", newline="\n")

    for speaker in ("mustafa", "aleena"):
        mine = [record for record in records if record["speaker"] == speaker]
        lines = [
            f"# Recording script: {speaker.title()} ({len(mine)} notes)",
            "",
            "1. Record each note separately on your phone or laptop. Read **exactly** these words, including the",
            "   self-corrections and the Roman Urdu. If you slip, record that note again.",
            "2. Follow the style and the place on each note. Don't add noise afterwards in software.",
            "3. Save it in `eval/datasets/transcription/audio/` under the file name shown. If your recorder makes",
            "   m4a, mp3 or wav, convert it: `ffmpeg -i recording.m4a -c:a libopus p1-01.webm`.",
            "4. Audio is git-ignored. Share the folder with each other privately.",
            "5. When all 60 files are there, run `eval/scripts/run_after_recordings` (.ps1 or .sh).",
            "",
        ]
        for noise in ("none", "low", "high"):
            group = [record for record in mine if record["noise"] == noise]
            lines += [f"## Noise: {noise} ({len(group)})", "", f"Record in {WHERE[noise]}.", ""]
            for record in group:
                lines += [
                    f"### `{record['id']}.webm`",
                    "",
                    f"*{record['language']}, {HOW[record['style']]}*",
                    "",
                    f"> {record['reference']}",
                    "",
                ]
        (folder / f"scripts_{speaker}.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return records


# ---------- VERIFY.md and the 20% overlap ----------


def spread(rows: list[dict], count: int) -> list[dict]:
    return [rows[int(index * len(rows) / count)] for index in range(count)]


def describe(entry: dict) -> str:
    gold, parts = entry["gold"], []
    for e in gold["events"]:
        when = f"{e['date'] or 'date unclear'}" + (f" {e['time']}" if e["time"] else "")
        parts.append(f"event `{e['modality']}`/{e['event_type']}: {e['description']}, {when}")
    for c in gold["commitments"]:
        parts.append(f"commitment `{c['direction']}`: {c['description']}, due {c['due_date'] or 'unclear'}")
    parts += [f"wish: {w['person_surface']} wants {w['item']}" for w in gold["wishes"]]
    parts += [f"{d['kind']}: {d['person_surface']} on {d['day']}/{d['month']}" for d in gold["important_dates"]]
    parts += [f"place: {p['name']} (from {p['recommended_by_surface']})" for p in gold["places"]]
    parts += [f"update: {s['target']} -> {s['new_state']}" for s in gold["status_updates"]]
    parts.append("people: " + (", ".join(f"{m['surface_text']}={m['person_key']}" for m in gold["mentions"]) or "none"))
    return "; ".join(parts) if len(parts) > 1 else f"no facts; {parts[0]}"


def verification(test: list, shots: list, qa: list, corrections: list, data: Path) -> None:
    files = (
        ("Entries", "extraction/test.jsonl", test, describe, lambda e: e["text"]),
        ("Screenshots", "screenshots/test.jsonl", shots,
         lambda s: ", ".join(f"{k}={v or '-'}" for k, v in s["gold"].items()),
         lambda s: f"[image](screenshots/images/{s['id']}.png)"),
        ("Questions", "qa/test.jsonl", qa,
         lambda q: f"{q['type']}, {q['expected_route']}: {q['gold_answer']} (entries {', '.join(q['gold_entry_ids']) or 'none'})",
         lambda q: q["question"]),
        ("Corrections", "corrections/test.jsonl", corrections,
         lambda c: f"{c['gold_target_fact']} {c['gold_field']}: {c['gold_old_value']} -> {c['gold_new_value']}",
         lambda c: c["input"]),
    )
    overlap = {title: spread(rows, round(len(rows) * 0.2)) for title, _, rows, _, _ in files}

    lines = [
        "# Verifying the labels",
        "",
        "Every label is an AI-drafted draft until a person ticks it here. Dates, counts, last-seen and",
        "next-occurrence were checked in code (`eval/generate/build.py`), but only a person can say whether",
        "the meaning is right.",
        "",
        "## Order of work",
        "",
        "> **Faster way: [VERIFY_HOWTO.md](VERIFY_HOWTO.md).** The same work in spreadsheets (`verify/*.xlsx`), with",
        "> suspicious labels flagged first and fixes applied by `eval/scripts/apply_verification.py`.",
        "",
        "1. **First, both of you label the 20% overlap without reading this checklist or the jsonl files.**",
        "   Read `verify/overlap_items.md`, fill in your own CSV (`verify/labels_mustafa.csv` or",
        "   `verify/labels_aleena.csv`), and don't compare until both are complete.",
        "2. Run `python eval/scripts/kappa.py`. Discuss every disagreement it lists.",
        "3. Then work through your half below. Tick a box when the gold is right.",
        "4. If it is wrong, fix the **source** in `eval/generate/`, run `python eval/generate/build.py`,",
        "   re-tick, and note it under Changes. Never edit the generated jsonl. Rerun the evaluation afterwards.",
        "",
        "Conventions: next Friday is the first Friday after the recording, next to next is a week later,",
        "next week is its Monday, weekend is its Saturday, after X is the day after and before X the day before.",
        '"Sometime", "soon", "next month" and anchors without a date stay null. A place is gold only if it was',
        "recommended. An event's own venue is its `place`.",
        "",
        "Transcription has no separate check: its references are the entry texts. Tick the recording in your script.",
        "",
    ]
    for person, personas in (("Mustafa", "1-4"), ("Aleena", "5-8")):
        lines += [f"## {person}: personas {personas}", ""]
        for title, path, rows, gold_of, shown in files:
            mine = [row for row in rows if OWNER[row["persona"]] == person]
            lines += [f"### {title} ({len(mine)}), `{path}`", ""]
            for row in mine:
                both = " **(overlap)**" if row in overlap[title] else ""
                lines += [f"- [ ] `{row['id']}`{both} {shown(row)}", f"  - gold: {gold_of(row)}"]
            lines.append("")
    lines += ["## Changes", "", "| date | who | id | what was wrong | fixed |", "|---|---|---|---|---|", ""]
    (data / "VERIFY.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")

    blind(overlap, test, corrections, data / "verify")


def blind(overlap: dict, test: list, corrections: list, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Overlap set: label on your own",
        "",
        "No gold here on purpose. Write answers in your CSV's `label` column, using the allowed values.",
        "Dates are YYYY-MM-DD, or `none`. Where there are several, use the first one in the text.",
        "",
        "Questions are asked on Monday 23 November 2026. For a question's type, read that persona's entries",
        "at the end of this file.",
        "",
        "## Entries",
        "",
    ]
    rows = []
    anchors_note = "anchors are in `../anchors.json`"
    for entry in overlap["Entries"]:
        lines += [f"### {entry['id']} ({entry['recorded_at'][:16]}, persona {entry['persona']}, {anchors_note})",
                  "", f"> {entry['text']}", ""]
        rows += [
            (entry["id"], "event_count", "0|1|2|3"),
            (entry["id"], "first_event_modality", "happened|planned|tentative|cancelled|none"),
            (entry["id"], "first_event_type", "meeting|occasion|other|none"),
            (entry["id"], "first_event_date", "YYYY-MM-DD|none"),
            (entry["id"], "commitment_direction", "i_owe|owed_to_me|both|none"),
            (entry["id"], "first_due_date", "YYYY-MM-DD|none"),
            (entry["id"], "has_wish", "yes|no"),
            (entry["id"], "has_yearly_date", "yes|no"),
        ]
    lines += ["## Screenshots", ""]
    for shot in overlap["Screenshots"]:
        lines += [f"### {shot['id']} (uploaded {shot['uploaded_at'][:10]})", "",
                  f"![{shot['id']}](../screenshots/images/{shot['id']}.png)", ""]
        rows += [
            (shot["id"], "category", "event_poster|invitation|ticket|recipe|note|other"),
            (shot["id"], "event_date", "YYYY-MM-DD|none"),
        ]
    lines += ["## Questions", ""]
    for question in overlap["Questions"]:
        lines += [f"- `{question['id']}` (persona {question['persona']}): {question['question']}"]
        rows += [
            (question["id"], "type", "exact|temporal|fuzzy|unanswerable|partial|conflict|injection"),
            (question["id"], "route", "sql|rag|both"),
        ]
    lines += ["", "## Corrections", ""]
    for correction in overlap["Corrections"]:
        lines += [f"- `{correction['id']}` (persona {correction['persona']}): {correction['input']}"]
        rows += [
            (correction["id"], "target_entry", "the id of the entry it corrects"),
            (correction["id"], "field", "date|time|state|modality"),
        ]
    lines += ["", "## The personas' entries", ""]
    for entry in test:
        lines.append(f"- `{entry['id']}` {entry['recorded_at'][:10]}: {entry['text']}")
    (folder / "overlap_items.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    for person in ("mustafa", "aleena"):
        path = folder / f"labels_{person}.csv"
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as handle:
                if any((row.get("label") or "").strip() for row in csv.DictReader(handle)):
                    continue  # never overwrite labels somebody typed
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["item_id", "field", "allowed", "label"])
            writer.writerows((*row, "") for row in rows)
