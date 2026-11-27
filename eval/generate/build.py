"""Build every dataset in SPEC 11 from the gold-first sources, and verify it in code.

    python eval/generate/build.py            # everything
    python eval/generate/build.py --no-images

Any mismatch stops the build: fix the source, never the generated file. Gold dates, counts, last-seen and
next-occurrence come from goldcalc.py, which shares no code with the system under test.
"""

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

import goldcalc

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "datasets"
NOW = dt.datetime.fromisoformat("2026-11-23T12:00:00+05:00")
TODAY = NOW.date()

EVENT_TYPES = {"m": "meeting", "o": "occasion", "x": "other"}
MODALITIES = {"h": "happened", "p": "planned", "t": "tentative", "c": "cancelled"}
KINDS = {"b": "birthday", "a": "anniversary", "o": "other"}
SECTION = {"e": "events", "p": "places", "c": "commitments", "w": "wishes", "b": "important_dates"}
STYLES = {"rambling", "rushed", "storytelling", "list", "self_correcting"}
ALIASES = {
    "Eid": ["eid"],
    "exams end": ["exams", "finals", "end of exams"],
    "mids": ["midterms", "mid terms", "mid exams"],
    "semester start": ["new semester", "start of semester", "semester starts"],
}
URDU_WORDS = re.compile(
    r"\b(?:aaj|kal|parson|ke|ko|ki|ka|hai|mein|mujhe|agle|pichle|tak|baad|pehle|din|shaam|jald|kuch|pe)\b", re.I
)


class Mistake(Exception):
    pass


def need(condition, *what) -> None:
    if not condition:
        raise Mistake(" ".join(str(part) for part in what))


# ---------- Reading the sources ----------


def read_entries(name: str, personas: dict, entries: dict) -> None:
    persona = entry = None
    for number, line in enumerate((HERE / name).read_text(encoding="utf-8").splitlines(), start=1):
        where = f"{name}:{number}"
        if not line.strip() or line.startswith("//"):
            continue
        kind, body = line[0], line[1:].strip()
        if line.startswith("##"):
            day, clock, language, style = line[2:].split()
            need(language in ("en", "mixed") and style in STYLES, where, "bad language or style")
            count = sum(e["persona"] == persona["key"] for e in entries.values()) + 1
            entry = {
                "id": f"{persona['key']}-{count:02}",
                "persona": persona["key"],
                "recorded_at": f"2026-{day}T{clock}:00+05:00",
                "text": "",
                "language": language,
                "style": style,
                "gold": {key: [] for key in (
                    "mentions", "events", "places", "commitments", "wishes", "important_dates", "status_updates"
                )},
            }
            entries[entry["id"]] = entry
        elif kind == "@":
            key, shown, who, anchors = [part.strip() for part in body.split("|")]
            values = dict(part.strip().split("=") for part in anchors.split(","))
            need(list(values.values()).count("null") == 1, where, "exactly one null anchor")
            persona = {
                "key": key,
                "name": shown,
                "description": who,
                "people": [],
                "anchors": [
                    {"name": n, "aliases": ALIASES[n], "date": None if v == "null" else v} for n, v in values.items()
                ],
            }
            personas[key] = persona
        elif kind == "+":
            key, shown, relation, label = [part.strip() for part in body.split("|")]
            persona["people"].append(
                {"key": key, "display_name": shown, "relation": relation or None, "disambiguator": label or None}
            )
        elif kind == ">":
            entry["text"] = body
        else:
            try:
                read_fact(kind, body, persona, entry)
            except (ValueError, KeyError, IndexError) as error:
                raise Mistake(f"{where}: {error!r}") from error


def read_fact(kind: str, body: str, persona: dict, entry: dict) -> None:
    gold = entry["gold"]
    said_on = dt.date.fromisoformat(entry["recorded_at"][:10])
    anchors = {a["name"]: dt.date.fromisoformat(a["date"]) if a["date"] else None for a in persona["anchors"]}
    if kind == "M":
        for item in body.split(","):
            key, surface = item.strip().split("=", 1)
            surface, _, hint = surface.partition(":")
            need(key in {p["key"] for p in persona["people"]}, entry["id"], "unknown person", key)
            gold["mentions"].append({"surface_text": surface, "person_key": key, "relation_hint": hint or None})
        return

    first, *rest = [part.strip() for part in body.split("|")]
    surfaces = {m["person_key"]: m["surface_text"] for m in gold["mentions"]}
    code = {"E": "e", "C": "c", "W": "w", "B": "b", "P": "p"}.get(kind)
    fact_id = f"{entry['id']}.{code}{len(gold[SECTION[code]]) + 1}" if code else None

    def dated(text: str) -> dict:
        phrase, rule = text.rsplit("~", 1)
        day = goldcalc.day_of(rule, said_on, anchors)
        return {
            "date": day.isoformat() if day else None,
            "date_phrase": phrase,
            "date_rule": rule,
            "phrase_type": goldcalc.phrase_type(rule),
        }

    def also(fact: dict, part: str, date_field: str) -> None:
        # "also type=m" / "also date=-1" / "also date=?": a second reading the text equally supports. The label
        # is marked ambiguous and the scorers accept either value (VERIFICATION_LOG.md, re-examination).
        field, value = part[len("also "):].split("=", 1)
        if field == "type":
            fact.setdefault("ambiguous", {}).setdefault("event_type", []).append(EVENT_TYPES[value])
        elif field == "date":
            day = goldcalc.day_of(value, said_on, anchors)
            fact.setdefault("ambiguous", {}).setdefault(date_field, []).append(day.isoformat() if day else None)
        else:
            raise ValueError(f"{entry['id']}: unknown 'also' field {field}")

    if kind == "E":
        type_code, modality, keys = first.split()
        people = [] if keys == "-" else keys.split(",")
        event = {
            "id": fact_id,
            "description": rest[0],
            "event_type": EVENT_TYPES[type_code],
            "modality": MODALITIES[modality],
            "people": people,
            "people_surfaces": [surfaces[key] for key in people],
            "place": None,
            "date": None,
            "date_phrase": None,
            "date_rule": None,
            "phrase_type": None,
            "time": None,
            "time_phrase": None,
        }
        for part in rest[1:]:
            if part.startswith("@"):
                event["place"] = part[1:]
            elif part.startswith("t="):
                event["time_phrase"], event["time"] = part[2:].rsplit("~", 1)
            elif part.startswith("also "):
                also(event, part, "date")
            else:
                event.update(dated(part))
        gold["events"].append(event)
    elif kind == "C":
        key = None if first[1:] == "-" else first[1:]
        commitment = {
            "id": fact_id,
            "description": rest[0],
            "direction": {">": "i_owe", "<": "owed_to_me"}[first[0]],
            "counterpart": key,
            "counterpart_surface": surfaces[key] if key else None,
            "due_date": None,
            "date_phrase": None,
            "date_rule": None,
            "phrase_type": None,
        }
        if len(rest) > 1:
            found = dated(rest[1])
            commitment.update(found, due_date=found["date"])
            del commitment["date"]
        for part in rest[2:]:
            need(part.startswith("also "), entry["id"], "unknown commitment part", part)
            also(commitment, part, "due_date")
        gold["commitments"].append(commitment)
    elif kind == "W":
        gold["wishes"].append({"id": fact_id, "person": first, "person_surface": surfaces[first], "item": rest[0]})
    elif kind == "B":
        key, which = first.split()
        phrase, value = rest[0].rsplit("~", 1)
        month, day = map(int, value.split("-"))
        dt.date(2000, month, day)
        gold["important_dates"].append(
            {"id": fact_id, "person": key, "person_surface": surfaces[key], "kind": KINDS[which], "month": month,
             "day": day, "date_phrase": phrase, "phrase_type": "explicit"}
        )
    elif kind == "P":
        name, key = [part.strip() for part in body.rsplit("<", 1)]
        gold["places"].append(
            {"id": fact_id, "name": name, "recommended_by": key, "recommended_by_surface": surfaces[key]}
        )
    elif kind == "S":
        match = re.fullmatch(r"([ce])=(\S+) (done|cancelled)", first)
        gold["status_updates"].append(
            {"description": rest[0], "refers_to": {"c": "commitment", "e": "event"}[match[1]],
             "target": match[2], "new_state": match[3]}
        )
    else:
        raise ValueError(f"unknown line {kind}")


# ---------- Derived gold ----------


class Memory:
    """The test personas' memory as the gold says it is, after their status updates."""

    def __init__(self, entries: dict):
        self.entries = entries
        self.facts, self.entry_of, self.done = {}, {}, set()
        for entry in entries.values():
            for section in SECTION.values():
                for fact in entry["gold"][section]:
                    self.facts[fact["id"]], self.entry_of[fact["id"]] = fact, entry["id"]
            for update in entry["gold"]["status_updates"]:
                self.done.add(update["target"])

    def of(self, persona: str, section: str):
        for entry in self.entries.values():
            if entry["persona"] == persona:
                yield from ((entry, fact) for fact in entry["gold"][section])

    def happened(self, persona: str, key: str) -> list[tuple[dt.date, dict, dict]]:
        found = []
        for entry, event in self.of(persona, "events"):
            if key in event["people"] and event["modality"] == "happened":
                day = event["date"] or (None if event["date_phrase"] else entry["recorded_at"][:10])
                if day and day <= TODAY.isoformat():
                    found.append((dt.date.fromisoformat(day), entry, event))
        return sorted(found, key=lambda row: row[0])


def question_gold(memory: Memory, persona: dict, rule: str, question: str = "") -> tuple[str, list[str], dict]:
    """(answer in words, entry ids, what code can check)"""
    key = persona["key"]
    names = {p["key"]: p["display_name"] for p in persona["people"]}
    kind, _, rest = rule.partition(":")
    if rule == "none":
        return "I don't know based on your entries.", [], {}
    if kind == "last":
        rows = memory.happened(key, rest)
        need(rows, rule, "never seen")
        day = rows[-1][0]
        ties = [row for row in rows if row[0] == day]
        return goldcalc.words(day), [row[1]["id"] for row in ties], {"dates": [day.isoformat()]}
    if kind == "count":
        who, span = rest.split(":")
        start, end = [dt.date.fromisoformat(x) for x in span.split("..")]
        rows = [r for r in memory.happened(key, who) if r[2]["event_type"] == "meeting" and start <= r[0] <= end]
        need(rows, rule, "a zero count cannot cite anything")
        return f"{len(rows)} time(s)", sorted({r[1]["id"] for r in rows}), {"count": len(rows)}
    if kind == "date":
        fact = memory.facts[rest]
        day = fact.get("date") or fact.get("due_date")
        need(day, rule, "has no date")
        extra = f" ({fact['modality']})" if "modality" in fact else ""
        return goldcalc.words(dt.date.fromisoformat(day)) + extra, [memory.entry_of[rest]], {"dates": [day]}
    if kind == "next":
        who, which = rest.split(":")
        rows = [(e, f) for e, f in memory.of(key, "important_dates") if (f["person"], f["kind"]) == (who, which)]
        need(len({(f["month"], f["day"]) for _, f in rows}) == 1, rule, "needs one undisputed date")
        day = goldcalc.next_yearly(rows[0][1]["month"], rows[0][1]["day"], TODAY)
        return goldcalc.words(day), [e["id"] for e, _ in rows], {"dates": [day.isoformat()], "year_optional": True}
    if kind == "open":
        direction, who = {">": "i_owe", "<": "owed_to_me"}[rest[0]], rest[1:]
        rows = [
            (e, c)
            for e, c in memory.of(key, "commitments")
            if c["direction"] == direction and c["id"] not in memory.done and who in ("*", c["counterpart"])
        ]
        need(rows, rule, "nothing open")
        parts = [
            f"{c['description']}"
            + (f", due {goldcalc.words(dt.date.fromisoformat(c['due_date']))}" if c["due_date"] else "")
            for _, c in rows
        ]
        due = sorted({c["due_date"] for _, c in rows if c["due_date"]})
        asked_when = re.search(r"\b(?:when|kab)\b", question, re.I)  # only then must the answer give the dates
        return "; ".join(parts), sorted({e["id"] for e, _ in rows}), {"dates": due} if asked_when else {}
    if kind == "events":
        start, end = rest.split("..")
        rows = [
            (e, f)
            for e, f in memory.of(key, "events")
            if f["date"] and start <= f["date"] <= end and f["modality"] in ("planned", "tentative")
        ]
        need(rows, rule, "nothing planned")
        answer = "; ".join(f"{f['description']} ({f['modality']})" for _, f in rows)
        return answer, sorted({e["id"] for e, _ in rows}), {}
    if kind in ("fact", "part"):
        ids, text = rest.split("=", 1)
        found = []
        for item in ids.split(","):
            found.append(memory.entry_of[item] if item in memory.entry_of else item)
            need(found[-1] in memory.entries and found[-1].startswith(f"{key}-"), rule, "unknown entry or fact")
            fact = memory.facts.get(item, {})
            stated = re.search(r"(\d{1,2}) (January|October|November|December) 2026", text)
            if stated and (day := fact.get("date") or fact.get("due_date")):
                need(text.find(goldcalc.words(dt.date.fromisoformat(day))) >= 0, rule, "says the wrong date, gold", day)
        answer, _, missing = text.partition("~")
        check = {"known": answer.strip(), "missing": missing.strip()} if kind == "part" else {}
        return " ".join((answer + missing).split()), found, check
    if kind == "clash":
        if "," in rest:
            rows = [memory.facts[item] for item in rest.split(",")]
            values = sorted({r["date"] for r in rows})
            need(len(values) == 2, rule, "no conflict")
            shown = [goldcalc.words(dt.date.fromisoformat(v)) for v in values]
            entry_ids = [memory.entry_of[item] for item in rest.split(",")]
        else:
            who, which = rest.split(":")
            rows = [(e, f) for e, f in memory.of(key, "important_dates") if (f["person"], f["kind"]) == (who, which)]
            values = sorted({f"2000-{f['month']:02}-{f['day']:02}" for _, f in rows})
            need(len(values) == 2, rule, "no conflict")
            shown = [f"{int(v[-2:])} {dt.date.fromisoformat(v):%B}" for v in values]
            shown = [f"{names[who]}: {value}" for value in shown]
            entry_ids = [e["id"] for e, _ in rows]
        return "Conflict, both must be shown: " + " vs ".join(shown), entry_ids, {
            "dates": values, "year_optional": True,
        }
    raise Mistake(f"unknown rule {rule}")


def build_questions(memory: Memory, personas: dict) -> list[dict]:
    rows, numbers = [], Counter()
    for line in (HERE / "questions.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("//"):
            continue
        head, question, rule, words = [part.strip() for part in line.split("|")]
        key, kind, route = head.split()
        answer, entry_ids, check = question_gold(memory, personas[key], rule, question)
        if words and kind == "unanswerable":
            text = " ".join(e["text"] for e in memory.entries.values() if e["persona"] == key).casefold()
            for word in words.split(";"):
                found = re.search(rf"(?<!\w){re.escape(word.strip().casefold())}(?!\w)", text)
                need(not found, key, question, "is answerable:", word)
        elif words:
            # "a/b; c" = (a or b) and c
            check["contains"] = [[w.strip() for w in group.split("/")] for group in words.split(";")]
        numbers[key] += 1
        rows.append(
            {
                "id": f"q-{key}-{numbers[key]:02}",
                "persona": key,
                "question": question,
                "type": kind,
                "expected_route": route,
                "asked_at": NOW.isoformat(),
                "gold_answer": answer,
                "gold_entry_ids": entry_ids,
                "gold_rule": rule,
                "check": check,
            }
        )
    return rows


def build_corrections(memory: Memory) -> list[dict]:
    rows = []
    for line in (HERE / "corrections.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("//"):
            continue
        persona, text, target, change = [part.strip() for part in line.split("|")]
        need(target in memory.facts and target.startswith(f"{persona}-"), text, "unknown target")
        need(target not in memory.done, text, "already done")
        change, _, check = change.partition(" check:")
        field, value = change.split("=", 1)
        fact = memory.facts[target]
        old = {
            "date": fact.get("date") or fact.get("due_date"),
            "time": fact.get("time"),
            "state": "open",
            "modality": fact.get("modality"),
        }[field]
        if check:
            need(dt.date.fromisoformat(old).weekday() == goldcalc.DAYS.index(check), text, "old is not a", check, old)
        if value.startswith("near:"):
            value = goldcalc.nearest_weekday(value[5:], dt.date.fromisoformat(old)).isoformat()
        need(value != old, text, "changes nothing")
        rows.append(
            {
                "id": f"c{len(rows) + 1:02}",
                "persona": persona,
                "setup_entry_ids": [e["id"] for e in memory.entries.values() if e["persona"] == persona],
                "input": text,
                "asked_at": NOW.isoformat(),
                "gold_target_fact": target,
                "gold_field": field,
                "gold_old_value": old,
                "gold_new_value": value,
            }
        )
    return rows


# ---------- Verification and statistics ----------


def verify_entry(entry: dict) -> None:
    text, gold = entry["text"].casefold(), entry["gold"]
    recorded = dt.date.fromisoformat(entry["recorded_at"][:10])
    need(text, entry["id"], "has no text")
    need(recorded <= TODAY, entry["id"], "recorded in the future")

    def present(value, what):
        if value:
            need(value.casefold() in text, entry["id"], what, repr(value), "is not in the text")

    for mention in gold["mentions"]:
        present(mention["surface_text"], "name")
    for item in [*gold["events"], *gold["commitments"], *gold["important_dates"]]:
        present(item.get("date_phrase"), "date phrase")
        present(item.get("time_phrase"), "time phrase")
    for place in gold["places"]:
        present(place["name"], "place")
    for event in gold["events"]:
        present(event["place"], "event place")
        if event["date"]:
            day = dt.date.fromisoformat(event["date"])
            if event["modality"] == "happened":
                need(day <= recorded, event["id"], "happened in the future")
            elif event["modality"] in ("planned", "tentative"):
                need(day >= recorded, event["id"], "is planned in the past")
    for commitment in gold["commitments"]:
        if commitment["due_date"]:
            need(commitment["due_date"] >= recorded.isoformat(), commitment["id"], "due before it was said")


def phrases(entries) -> list[dict]:
    found = []
    for entry in entries:
        for section in ("events", "commitments", "important_dates"):
            for fact in entry["gold"][section]:
                if fact["date_phrase"]:
                    found.append({**fact, "resolved": bool(fact.get("date") or fact.get("due_date") or fact.get("day"))})
    return found


def statistics(test: list, dev: list, personas: dict, qa: list, corrections: list, spoken: list, shots: list) -> dict:
    said = phrases(test)
    facts_in = lambda entry: sum(len(v) for k, v in entry["gold"].items() if k != "mentions")
    return {
        "personas": len(personas) - 1,
        "extraction": {
            "test": len(test),
            "dev": len(dev),
            "language": Counter(e["language"] for e in test),
            "style": Counter(e["style"] for e in test),
            "facts": {key: sum(len(e["gold"][key]) for e in test) for key in test[0]["gold"]},
            "modality": Counter(f["modality"] for e in test for f in e["gold"]["events"]),
            "zero_fact_entries": sum(not facts_in(e) for e in test),
            "date_phrases": len(said),
            "vague_or_relative_phrases": sum(f["phrase_type"] != "explicit" for f in said),
            "unresolved_phrases": sum(not f["resolved"] for f in said),
            "roman_urdu_phrases": sum(bool(URDU_WORDS.search(f["date_phrase"])) for f in said),
            "phrase_types": Counter(f["phrase_type"] for f in said),
        },
        "transcription": {
            "test": len(spoken),
            "source": "Google FLEURS test (real read speech, not ours); see transcription/public/SOURCES.md",
            "language": Counter(r["language"] for r in spoken),
        },
        "screenshots": {
            "test": len(shots),
            "category": Counter(r["gold"]["category"] for r in shots),
            "effect": Counter(r["effect"] for r in shots),
        },
        "qa": {
            "test": sum(r["persona"] != "dev" for r in qa),
            "dev": sum(r["persona"] == "dev" for r in qa),
            "type": Counter(r["type"] for r in qa if r["persona"] != "dev"),
            "route": Counter(r["expected_route"] for r in qa if r["persona"] != "dev"),
        },
        "corrections": {"test": len(corrections), "field": Counter(r["gold_field"] for r in corrections)},
    }


def check_targets(stats: dict) -> None:
    extraction, qa = stats["extraction"], stats["qa"]
    need(stats["personas"] == 8, "8 personas")
    need((extraction["test"], extraction["dev"]) == (100, 20), "100 + 20 entries", extraction["test"], extraction["dev"])
    need(35 <= extraction["language"]["mixed"] <= 45, "about 40% mixed", extraction["language"])
    need(extraction["vague_or_relative_phrases"] >= 50, "50+ vague phrases")
    need(extraction["zero_fact_entries"] >= 5, "some zero-fact entries", extraction["zero_fact_entries"])
    spoken = stats["transcription"]
    need(spoken["test"] in (0, 50), "50 FLEURS clips (25 en, 25 ur) once fetched", spoken["test"])
    need(stats["screenshots"]["test"] == 50, "50 screenshots")
    need((qa["test"], qa["dev"]) == (100, 10), "100 + 10 questions", qa["test"], qa["dev"])
    need(qa["type"]["unanswerable"] + qa["type"]["partial"] >= 34, "a third unanswerable or partial")
    need(stats["corrections"]["test"] == 25, "25 corrections")


def write_jsonl(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-images", action="store_true")
    args = parser.parse_args()

    personas, entries = {}, {}
    try:
        for name in ("entries_p1_p4.txt", "entries_p5_p8.txt", "entries_dev.txt"):
            read_entries(name, personas, entries)
        for entry in entries.values():
            verify_entry(entry)
        memory = Memory(entries)
        for entry in entries.values():
            for update in entry["gold"]["status_updates"]:
                need(update["target"] in memory.facts, entry["id"], "updates an unknown fact")
                source = entries[memory.entry_of[update["target"]]]
                need(source["recorded_at"] < entry["recorded_at"], entry["id"], "updates a later fact")

        test = [e for e in entries.values() if e["persona"] != "dev"]
        dev = [e for e in entries.values() if e["persona"] == "dev"]
        qa = build_questions(memory, personas)
        corrections = build_corrections(memory)

        import documents

        # Transcription uses public FLEURS clips (D84); we no longer generate scripts for our own recordings.
        public = DATA / "transcription" / "public" / "test.jsonl"
        spoken = [json.loads(line) for line in public.read_text(encoding="utf-8").splitlines() if line] if public.exists() else []
        if args.no_images:
            text = (DATA / "screenshots" / "test.jsonl").read_text(encoding="utf-8")
            shots = [json.loads(line) for line in text.splitlines()]
        else:
            import render_screenshots

            shots = render_screenshots.build()
        stats = statistics(test, dev, personas, qa, corrections, spoken, shots)
        check_targets(stats)
    except (Mistake, AssertionError) as error:
        print("GOLD MISMATCH:", error)
        return 1

    write_json(
        DATA / "personas.json",
        {
            "note": "Invented people. The dev persona is for prompt work and is never scored.",
            "now": NOW.isoformat(),
            "personas": [
                {"split": "dev" if p["key"] == "dev" else "test", **{k: v for k, v in p.items() if k != "anchors"}}
                for p in personas.values()
            ],
        },
    )
    write_json(DATA / "anchors.json", {key: p["anchors"] for key, p in personas.items()})
    write_jsonl(DATA / "extraction" / "test.jsonl", test)
    write_jsonl(DATA / "extraction" / "dev.jsonl", dev)
    write_jsonl(DATA / "qa" / "test.jsonl", [r for r in qa if r["persona"] != "dev"])
    write_jsonl(DATA / "qa" / "dev.jsonl", [r for r in qa if r["persona"] == "dev"])
    write_jsonl(DATA / "corrections" / "test.jsonl", corrections)
    write_json(DATA / "stats.json", stats)
    documents.verification(test, shots, [r for r in qa if r["persona"] != "dev"], corrections, DATA)
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
