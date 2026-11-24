"""Human label verification, made fast (VERIFY_HOWTO.md). No model calls anywhere in this file.

1. `rows()` turns every line of the gold sources in eval/generate/ into one reviewable row: the item, its
   text, each gold field in its own column, the exact source line and where it is.
2. `audit()` runs consistency checks on those rows and the generated datasets, and flags what looks wrong,
   with the reason. A flag is a hint for the person checking, never a verdict: some flags point at a weakness
   of the app (the date resolver disagreeing with the gold) rather than at a wrong label.
3. `apply_fixes()` writes the corrections people typed into the sheets back into eval/generate/, after checking
   that each source line is still exactly what the sheet showed.

Who checks what (VERIFY.md): Mustafa personas p1 to p4, Aleena p5 to p8. Dev data is not verified.
"""

import datetime as dt
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from evallib import common

from rapidfuzz import fuzz

GENERATE = common.EVAL / "generate"
VERIFY = common.DATA / "verify"
OWNERS = {"mustafa": ("p1", "p2", "p3", "p4"), "aleena": ("p5", "p6", "p7", "p8")}
KINDS = {"M": "names", "E": "event", "C": "promise", "W": "wish", "B": "yearly date", "P": "place", "S": "status update"}
SECTIONS = {"E": "events", "C": "commitments", "W": "wishes", "B": "important_dates", "P": "places", "S": "status_updates"}
WEEKDAYS = {
    0: ("monday", "mon", "peer", "pir"), 1: ("tuesday", "tue", "mangal"), 2: ("wednesday", "wed", "budh", "budh"),
    3: ("thursday", "thu", "jumeraat", "jumerat"), 4: ("friday", "fri", "jumma", "juma", "jumay", "jumme"),
    5: ("saturday", "sat", "hafta", "haftay", "hafte"), 6: ("sunday", "sun", "itwaar", "itwar", "itwaar"),
}
HEDGES = re.compile(r"\b(might|maybe|may be|perhaps|probably|possibly|not sure|if|shayad|shaayad|ho sakta|will see|dekhte)\b", re.I)
I_OWE = re.compile(r"\b(i promised|i'll|i will|i have to|i need to|i must|i owe|mujhe|main .* doon?ga|maine wada)\b", re.I)
THEY_OWE = re.compile(r"\b(he'll|she'll|he will|she will|they'll|they will|promised (he|she|they)|will return|owes me|wapis karega|wapis karegi|degi|dega)\b", re.I)
PKT = ZoneInfo("Asia/Karachi")


@dataclass
class Row:
    sheet: str  # entries, questions, corrections, screenshots
    item: str  # dataset id (p1-01, p1-01.e1, q-p1-03, c04, s12)
    persona: str
    kind: str
    file: str
    line: int  # 1-based line number in the source file
    source: str  # the exact source line
    text: str = ""  # entry text, question or input
    fields: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)

    @property
    def where(self) -> str:
        return f"{self.file}:{self.line}"


def _load(dataset: str, split: str = "test") -> list[dict]:
    path = common.DATA / dataset / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _lines(name: str) -> list[str]:
    return (GENERATE / name).read_text(encoding="utf-8").splitlines()


# ---------- Rows from the sources ----------


def entry_rows(entries: dict[str, dict], personas: dict[str, dict]) -> list[Row]:
    found = []
    for name in ("entries_p1_p4.txt", "entries_p5_p8.txt"):
        persona, count, current, header = None, defaultdict(int), None, None
        seen = defaultdict(int)
        for number, line in enumerate(_lines(name), start=1):
            if not line.strip() or line.startswith("//"):
                continue
            if line.startswith("@"):
                persona = line[1:].split("|")[0].strip()
                continue
            if line.startswith("+"):
                continue
            if line.startswith("##"):
                count[persona] += 1
                current, header, seen = f"{persona}-{count[persona]:02d}", (number, line), defaultdict(int)
                continue
            entry = entries.get(current)
            if entry is None:
                continue
            if line.startswith(">"):
                text = line[1:].strip()
                if text != entry["text"]:
                    raise SystemExit(f"{name}:{number} does not match {current}; rebuild with build.py first")
                listed = sum(len(entry["gold"][s]) for s in SECTIONS.values())
                found.append(Row("entries", current, persona, "entry (anything missing?)", name, header[0], header[1],
                                 text, {"facts listed": listed, "recorded": entry["recorded_at"][:16].replace("T", " ")}))
                continue
            kind = line[0]
            if kind not in KINDS:
                continue
            gold = entry["gold"]
            row = Row("entries", current, persona, KINDS[kind], name, number, line, entry["text"])
            if kind == "M":
                row.fields = {"names": ", ".join(f"{m['surface_text']} = {m['person_key']}" for m in gold["mentions"]),
                              "relation said": ", ".join(m["relation_hint"] for m in gold["mentions"] if m["relation_hint"])}
            else:
                index = seen[kind]
                seen[kind] += 1
                fact = gold[SECTIONS[kind]][index]
                row.item = fact.get("id") or f"{current}.{kind.lower()}{index + 1}"
                row.fields = _fact_fields(kind, fact, personas[persona])
                row.fields["_fact"] = fact
            found.append(row)
    return found


def _person(persona: dict, key) -> str:
    who = next((p for p in persona["people"] if p["key"] == key), None)
    return f"{who['display_name']} ({key})" if who else (key or "")


def _fact_fields(kind: str, fact: dict, persona: dict) -> dict:
    if kind == "E":
        return {"type": fact["event_type"], "certainty": fact["modality"], "people": ", ".join(_person(persona, k) for k in fact["people"]),
                "description": fact["description"], "date phrase": fact["date_phrase"], "gold date": fact["date"],
                "time": fact["time"], "place": fact["place"], "rule": fact["date_rule"]}
    if kind == "C":
        return {"direction": fact["direction"], "people": _person(persona, fact["counterpart"]), "description": fact["description"],
                "date phrase": fact["date_phrase"], "gold date": fact["due_date"], "rule": fact["date_rule"]}
    if kind == "W":
        return {"people": _person(persona, fact["person"]), "description": fact["item"]}
    if kind == "B":
        return {"type": fact["kind"], "people": _person(persona, fact["person"]), "date phrase": fact["date_phrase"],
                "gold date": f"{fact['month']:02d}-{fact['day']:02d}"}
    if kind == "P":
        return {"place": fact["name"], "people": _person(persona, fact.get("recommended_by"))}
    return {"description": fact.get("description"), "target": fact.get("target"), "certainty": fact.get("new_state")}


def question_rows() -> list[Row]:
    questions = {(q["persona"], q["question"]): q for q in _load("qa")}
    found = []
    for number, line in enumerate(_lines("questions.txt"), start=1):
        if not line.strip() or line.startswith("//"):
            continue
        head, text, rule, words = [part.strip() for part in line.split("|")]
        persona, kind, route = head.split()
        q = questions.get((persona, text))
        if q is None:
            continue  # dev questions
        found.append(Row("questions", q["id"], persona, kind, "questions.txt", number, line, text, {
            "route": route, "gold rule": rule, "gold answer": q["gold_answer"],
            "cited entries": ", ".join(q["gold_entry_ids"]), "check": json.dumps(q["check"], ensure_ascii=False), "_q": q}))
    return found


def correction_rows() -> list[Row]:
    items = {c["input"]: c for c in _load("corrections")}
    found = []
    for number, line in enumerate(_lines("corrections.txt"), start=1):
        if not line.strip() or line.startswith("//"):
            continue
        persona, text, target, change = [part.strip() for part in line.split("|")]
        c = items.get(text)
        if c is None:
            continue
        found.append(Row("corrections", c["id"], persona, c["gold_field"], "corrections.txt", number, line, text, {
            "target fact": target, "old value": c["gold_old_value"], "new value": c["gold_new_value"], "_c": c}))
    return found


def screenshot_rows() -> list[Row]:
    shots = _load("screenshots")
    found, index = [], 0
    for number, line in enumerate(_lines("screenshots_source.txt"), start=1):
        if not line.strip() or line.startswith("//"):
            continue
        shot = shots[index]
        index += 1
        parts = [part.strip() for part in line.split("|")]
        if parts[4] != shot["gold"]["title"] and shot["gold"]["title"] is not None:
            raise SystemExit(f"screenshots_source.txt:{number} does not match {shot['id']}; rebuild first")
        gold = shot["gold"]
        found.append(Row("screenshots", shot["id"], shot["persona"], gold["category"], "screenshots_source.txt", number, line,
                         gold["title"] or "", {"printed date": parts[5], "gold date": gold["date"], "printed time": parts[6],
                                               "time": gold["time"], "place": gold["venue"], "uploaded": shot["uploaded_at"][:10],
                                               "_shot": shot}))
    return found


def rows() -> list[Row]:
    entries = {e["id"]: e for e in _load("extraction")}
    personas = {p["key"]: p for p in json.loads((common.DATA / "personas.json").read_text(encoding="utf-8"))["personas"]}
    found = entry_rows(entries, personas) + question_rows() + correction_rows() + screenshot_rows()
    audit(found, entries, personas)
    return found


def owner(persona: str) -> str | None:
    return next((name for name, keys in OWNERS.items() if persona in keys), None)


# ---------- Consistency checks (zero API calls) ----------


def _weekday_named(text: str) -> int | None:
    words = re.findall(r"[a-z]+", (text or "").casefold())
    for day, names in WEEKDAYS.items():
        if any(word in names for word in words):
            return day
    return None


def audit(found: list[Row], entries: dict, personas: dict) -> None:
    from app.services import dates

    anchors = {key: [SimpleNamespace(name=a["name"], aliases=list(a["aliases"]),
                                     date=dt.date.fromisoformat(a["date"]) if a["date"] else None)
                     for a in persona_anchors] for key, persona_anchors in
               json.loads((common.DATA / "anchors.json").read_text(encoding="utf-8")).items()}
    people = {key: {p["key"]: p for p in persona["people"]} for key, persona in personas.items()}
    surfaces: dict[tuple, set] = defaultdict(set)
    for entry in entries.values():
        for mention in entry["gold"]["mentions"]:
            surfaces[entry["persona"], mention["person_key"]].add(mention["surface_text"])

    for row in found:
        flag = row.flags.append
        if row.sheet == "entries" and "_fact" in row.fields:
            fact, entry = row.fields["_fact"], entries[row.item.split(".")[0]]
            text, said = entry["text"], dt.datetime.fromisoformat(entry["recorded_at"])
            for value in (fact.get("date_phrase"), fact.get("time_phrase"), fact.get("place"), fact.get("name")):
                if value and value.casefold() not in text.casefold():
                    flag(f'"{value}" is not in the entry text')
            gold_day = fact.get("date") or fact.get("due_date")
            phrase = fact.get("date_phrase")
            if phrase and gold_day:
                day = dt.date.fromisoformat(gold_day)
                named = _weekday_named(phrase)
                if named is not None and day.weekday() != named and "after" not in phrase.casefold():
                    flag(f"the phrase names a {dt.date(2026, 11, 16 + named):%A} but the gold date {gold_day} is a {day:%A}")
                prefer = "future" if row.kind == "promise" or fact.get("modality") in ("planned", "tentative") else "past"
                if row.kind != "yearly date":
                    resolved = dates.resolve(phrase, said, prefer, anchors.get(row.persona, []), fact.get("time_phrase"))
                    if resolved.resolved and resolved.date != day:
                        flag(f"the app's date code reads \"{phrase}\" as {resolved.date}, gold says {gold_day} "
                             "(either the label or the app is wrong)")
                    elif not resolved.resolved:
                        flag(f"the app's date code cannot resolve \"{phrase}\"; gold says {gold_day} (check the gold)")
                if row.kind == "event" and fact["modality"] == "happened" and day > said.date():
                    flag(f"marked happened but dated {gold_day}, after the entry was recorded")
                if row.kind == "event" and fact["modality"] == "planned" and day < said.date():
                    flag(f"marked planned but dated {gold_day}, before the entry was recorded")
            if row.kind == "event":
                sentence = _sentence(text, phrase, *fact["people_surfaces"])
                hedged = bool(HEDGES.search(sentence))
                if hedged and fact["modality"] not in ("tentative", "cancelled"):
                    flag(f"hedged words in \"{sentence[:70]}\" but certainty is {fact['modality']}")
                if fact["modality"] == "tentative" and not hedged:
                    flag("certainty is tentative but no hedge word was found near it")
            if row.kind == "promise":
                sentence = _sentence(text, phrase, fact.get("counterpart_surface"))
                if fact["direction"] == "i_owe" and THEY_OWE.search(sentence) and not I_OWE.search(sentence):
                    flag(f"marked i_owe but the sentence reads like they owe you: \"{sentence[:70]}\"")
                if fact["direction"] == "owed_to_me" and I_OWE.search(sentence) and not THEY_OWE.search(sentence):
                    flag(f"marked owed_to_me but the sentence reads like you owe: \"{sentence[:70]}\"")
        elif row.sheet == "entries" and row.kind == "names":
            entry = entries[row.item]
            for mention in entry["gold"]["mentions"]:
                person = people[row.persona].get(mention["person_key"])
                if mention["surface_text"].casefold() not in entry["text"].casefold():
                    flag(f'name "{mention["surface_text"]}" is not in the text')
                if person is None:
                    continue
                score = fuzz.partial_ratio(_bare(mention["surface_text"]), _bare(person["display_name"]))
                if score < 60 and len(mention["surface_text"]) > 2:
                    flag(f'"{mention["surface_text"]}" is linked to {person["display_name"]} ({person["key"]}): different name')
                hint = mention["relation_hint"]
                if hint and person["relation"] and not _related(hint, person):
                    flag(f'this entry calls {mention["surface_text"]} "{hint}" but {person["key"]} is "{person["relation"]}"')
        elif row.sheet == "questions":
            _audit_question(row, entries)
        elif row.sheet == "corrections":
            _audit_correction(row, entries)
        elif row.sheet == "screenshots":
            shot, gold = row.fields["_shot"], row.fields["_shot"]["gold"]
            if gold["date"]:
                day = dt.date.fromisoformat(gold["date"])
                named = _weekday_named(row.fields["printed date"])
                if named is not None and day.weekday() != named:
                    flag(f"printed weekday is not {day:%A} {gold['date']}")
                if day < dt.date.fromisoformat(shot["uploaded_at"][:10]) and gold["category"] != "ticket":
                    flag(f"event date {gold['date']} is before the upload day")
            printed = row.fields["printed time"].split("=")[0].strip().casefold()
            start = re.split(r"\s+(?:-|to)\s+", printed)[0]  # "11 - 5 pm" starts at 11, not at 5 pm
            if gold["time"] and start not in ("-", "") and re.search(r"p\.?\s?m", start):
                if int(gold["time"][:2]) < 12 and not start.startswith("12"):
                    flag(f"printed {printed!r} starts in the afternoon but gold time is {gold['time']}")


def _bare(name: str) -> str:
    return re.sub(r"\b(bhai|baji|khala|khalu|chacha|chachi|mamu|phupho|sir|madam|uncle|aunty|bhabhi|apa|api|sahab)\b", "",
                  name.casefold()).strip()


SAME = [{"office", "work", "colleague", "job"}, {"uni", "university", "class", "classmate", "senior", "junior"},
        {"cousin", "family"}, {"neighbour", "neighbor"}]


def _related(hint: str, person: dict) -> bool:
    said = set(re.findall(r"[a-z]+", hint.casefold()))
    known = set(re.findall(r"[a-z]+", f"{person['relation']} {person.get('disambiguator') or ''}".casefold()))
    if any(said & group and known & group for group in SAME):  # "office" and "work colleague" say the same
        return True
    return bool(said & known) or not said - {"my", "from", "the", "at", "work"}


def _sentence(text: str, *needles) -> str:
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s]
    for needle in filter(None, needles):
        for sentence in sentences:
            if needle.casefold() in sentence.casefold():
                return sentence
    return text


def _facts_of(entries: dict, ids: list[str]) -> list[dict]:
    found = []
    for entry_id in ids:
        gold = entries[entry_id]["gold"] if entry_id in entries else {}
        for section in SECTIONS.values():
            found += gold.get(section, [])
    return found


def _audit_question(row: Row, entries: dict) -> None:
    q, flag = row.fields["_q"], row.flags.append
    cited = [entries[i] for i in q["gold_entry_ids"] if i in entries]
    if len(cited) != len(q["gold_entry_ids"]):
        flag("cites an entry that does not exist")
    rule = q["gold_rule"]
    text = " ".join(e["text"] for e in cited).casefold()
    facts = _facts_of(entries, q["gold_entry_ids"])
    days = {f.get("date") or f.get("due_date") for f in facts} - {None}
    yearly = {f"{f['month']:02d}-{f['day']:02d}" for f in facts if "month" in f and f.get("month")}
    for wanted in q["check"].get("dates", []):
        if wanted not in days and wanted[5:] not in yearly:
            flag(f"the gold date {wanted} is not a date of any cited entry's facts")
    for group in q["check"].get("contains", []):
        if not any(word.casefold() in text or word.casefold() in q["gold_answer"].casefold() for word in group):
            flag(f"none of {group} appears in the cited entries")
    persona_entries = [e for e in entries.values() if e["persona"] == q["persona"]]
    asked = dt.datetime.fromisoformat(q["asked_at"]).date()
    if rule.startswith("last:"):
        key = rule.split(":")[1]
        seen = [dt.date.fromisoformat(f["date"]) for e in persona_entries for f in e["gold"]["events"]
                if key in f["people"] and f["modality"] == "happened" and f["date"] and dt.date.fromisoformat(f["date"]) <= asked]
        if seen and q["check"].get("dates") and max(seen).isoformat() not in q["check"]["dates"]:
            flag(f"recomputed last seen is {max(seen)}, gold says {q['check']['dates']}")
    if rule.startswith("count:"):
        _, key, span = rule.split(":")
        start, end = (dt.date.fromisoformat(x) for x in span.split(".."))
        count = sum(1 for e in persona_entries for f in e["gold"]["events"]
                    if key in f["people"] and f["modality"] == "happened" and f["event_type"] == "meeting"
                    and f["date"] and start <= dt.date.fromisoformat(f["date"]) <= end)
        if count != q["check"].get("count"):
            flag(f"recomputed meeting count is {count}, gold says {q['check'].get('count')}")
    if q["type"] == "unanswerable":
        for word in [w.strip() for w in (row.source.split("|")[3]).split(";") if w.strip()]:
            if word.casefold() in " ".join(e["text"] for e in persona_entries).casefold():
                flag(f'"{word}" does appear in this persona\'s entries, so it may be answerable')
    if q["type"] != "unanswerable" and not q["gold_entry_ids"] and q["type"] != "injection":
        flag("an answerable question with no cited entry")


def _audit_correction(row: Row, entries: dict) -> None:
    c, flag = row.fields["_c"], row.flags.append
    facts = {f["id"]: f for e in entries.values() for section in SECTIONS.values() for f in e["gold"][section] if f.get("id")}
    target = facts.get(c["gold_target_fact"])
    if target is None:
        flag("the target fact does not exist")
        return
    if c["gold_field"] == "date":
        current = target.get("date") or target.get("due_date")
        if current != c["gold_old_value"]:
            flag(f"old value {c['gold_old_value']} is not the target's gold date {current}")
        words = re.findall(r"[a-z]+", c["input"].casefold())
        named = [day for word in words for day, names in WEEKDAYS.items() if word in names]
        if named and re.match(r"^\d{4}-\d\d-\d\d$", c["gold_new_value"]):
            if dt.date.fromisoformat(c["gold_new_value"]).weekday() != named[0]:
                flag(f"the input names a {dt.date(2026, 11, 16 + named[0]):%A} but the new date {c['gold_new_value']} is not one")
    if c["gold_field"] == "time" and target.get("time") != (c["gold_old_value"] or None) and c["gold_old_value"]:
        flag(f"old time {c['gold_old_value']} is not the target's gold time {target.get('time')}")


# ---------- Applying what people corrected ----------


LEDGER = VERIFY / "applied.jsonl"
NL = chr(10)


def _key(fix: dict) -> str:
    return json.dumps([fix["file"], fix["item"], fix["line"], fix["source"], fix["fixed"].strip()], ensure_ascii=False)


def pending(fixes: list[dict]) -> list[dict]:
    """The fixes not applied by an earlier run (verify/applied.jsonl), so the daily run can repeat safely."""
    done = set(LEDGER.read_text(encoding="utf-8").splitlines()) if LEDGER.exists() else set()
    return [fix for fix in fixes if _key(fix) not in done]


def apply_fixes(fixes: list[dict]) -> list[str]:
    """fixes: {file, line, item, source, kind, fixed}. Returns what was done.

    A source line is found by its exact text, nearest to the line number the sheet recorded, because earlier
    fixes may have moved it; identical lines elsewhere (two "M ali=Ali") are left alone. If the line is gone,
    nothing in that file is changed."""
    by_file = defaultdict(list)
    for fix in fixes:
        by_file[fix["file"]].append(fix)
    done = []
    for name, items in by_file.items():
        path = GENERATE / name
        lines = path.read_text(encoding="utf-8").splitlines()
        for fix in sorted(items, key=lambda f: -f["line"]):  # bottom up: inserts don't move the ones left to do
            fixed = fix["fixed"].strip()
            matches = [i for i, line in enumerate(lines) if line == fix["source"]]
            if not matches:
                raise SystemExit(f"{name}:{fix['line']} is no longer \"{fix['source'][:60]}\". Someone edited the source "
                                 "by hand: make new sheets (make_verify_sheets.py) and copy your answers over.")
            index = min(matches, key=lambda i: abs(i - (fix["line"] - 1)))
            if fix["kind"].startswith("entry"):
                added = [part.strip() for part in fixed.split(";;") if part.strip()]
                text_at = next(i for i in range(index + 1, len(lines)) if lines[i].startswith(">"))
                lines[text_at:text_at] = added
                done.append(f"{name}:{fix['line']} {fix['item']}: added {len(added)} line(s)")
            elif fixed.upper() == "DELETE":
                del lines[index]
                done.append(f"{name}:{fix['line']} {fix['item']}: deleted")
            else:
                lines[index] = fixed
                done.append(f"{name}:{fix['line']} {fix['item']}: replaced")
        path.write_text(NL.join(lines) + NL, encoding="utf-8", newline=NL)
    return done


def record_applied(fixes: list[dict]) -> None:
    """Called once build.py has accepted the changed sources."""
    with LEDGER.open("a", encoding="utf-8", newline=NL) as handle:
        for fix in fixes:
            handle.write(_key(fix) + NL)
