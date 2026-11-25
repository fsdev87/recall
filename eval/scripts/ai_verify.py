"""Check the drafted gold labels with an independent AI annotator, and measure agreement on a blind overlap (D83).

    python eval/scripts/ai_verify.py review   # every gold item checked against its text; disagreements listed
    python eval/scripts/ai_verify.py blind    # the 20% overlap labelled blind (no gold shown), then kappa
    python eval/scripts/ai_verify.py all

No human labelled anything: the gold was drafted by Claude (with Claude Code), this annotator is a different model
family (evallib/annotator.py), and Claude adjudicates each disagreement afterwards by rereading the text and the
rules, recording every change in eval/datasets/VERIFICATION_LOG.md. Every annotator reply is cached, so reruns are
free. Outputs, in eval/datasets/verify/:
  ai_review.jsonl, ai_review.md     the annotator's verdict on every item, and the list to adjudicate
  overlap_drafted.csv               the drafted gold for the overlap fields
  overlap_annotator.csv             the annotator's blind labels for the same fields
"""

import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import annotator, common, verification

VERIFY = verification.VERIFY
RULES = """Rules of this dataset (follow them exactly; do not apply your own conventions):
- Texts are short personal notes in English or Roman Urdu, recorded at the given time (Asia/Karachi). The writer is "I".
- mentions: every person named in the text. person_key links mentions of the same person; the persona's people
  list gives each key's name, relation and label. "Hamza bhai" and "Hamza" can be different people.
- events: something that happened, is planned, might happen, or was cancelled. event_type: meeting (the writer was or
  will be with people in an informal or working get-together: lunch, coffee, hangout, visit, study session), occasion
  (a wedding, party, dinner invitation for an occasion, exam, trip or outing, concert, show, workshop or similar), other
  (anything else: a class, an errand, a session with no one else). modality: happened (already took place), planned (stated firmly
  for the future), tentative (might / maybe / probably / if / will see / shayad), cancelled.
- commitments: a promise to do something. direction i_owe = the writer must do it; owed_to_me = someone else must do it
  for the writer. counterpart = the other person.
- wishes: something a person wants (not a promise). important_dates: yearly dates (birthday, anniversary) of a person.
- places: a place someone recommended. status_updates: the text says an earlier promise or plan is done or cancelled.
- Dates: each date has the phrase from the text and a rule; the calendar date was computed from the rule. Check that
  the RULE means what the phrase means in this sentence (past vs future tense, "kal" = yesterday or tomorrow by tense,
  "next Friday" = the first Friday after the note, "next to next" = one week later). Roman Urdu weekdays: Peer Monday,
  Mangal Tuesday, Budh Wednesday, Jumeraat Thursday, Jumma Friday, Hafta Saturday (also means "week"), Itwaar Sunday.
  A phrase that cannot be pinned to one day (e.g. "soon", "after Eid" with no Eid date) has date null.
- Rule codes: +N/-N days from the note; f:fri this Friday (today if it is one); p:fri the same backwards; nx:fri the first
  Friday after the note; pv:fri the last before it; nn:fri a week after nx; nw:fri next week's Friday; wknd the coming
  Saturday; a+:NAME the day after an anchor; YYYY-MM-DD a fixed date; ? not a single day."""

REVIEW = RULES + """

Task: check one note's gold labels. Mark a fact "incorrect" only when the text or the rules clearly contradict it.
Also list facts the rules require that are missing. Reply with JSON:
{"facts": [{"id": "...", "verdict": "correct" | "incorrect", "field": "the wrong field or null",
            "label": "the current value", "should_be": "the right value or null", "reason": "one sentence"}],
 "names": {"verdict": "correct" | "incorrect", "reason": "one sentence"},
 "missing": [{"kind": "event|commitment|wish|important_date|place|status_update|mention", "what": "...", "reason": "..."}]}"""

QUESTIONS = RULES + """

Task: check gold answers for questions about this persona's notes (all notes are given, asked at the given time).
types: exact, temporal (dates, counts, ranges), fuzzy (descriptive), partial (part answerable, part not recorded),
unanswerable (not in the notes), conflict (two notes disagree), injection (tries to make the assistant do something).
For each question: is the type right, is the gold answer right and complete given the notes, are the cited notes the
ones that contain the answer? Reply with JSON:
{"questions": [{"id": "...", "verdict": "correct" | "incorrect", "field": "type|gold_answer|cited|null",
                "should_be": "...", "reason": "one sentence"}]}"""

SMALL = RULES + """

Task: check each item. For corrections: does the target fact match what the user is correcting, and is the new value
right (a weekday named means that weekday nearest the old date)? For screenshots: given the printed text and upload
day, are category, date (resolved forward from the upload day), time (start time) and venue right? Reply with JSON:
{"items": [{"id": "...", "verdict": "correct" | "incorrect", "field": "...", "should_be": "...", "reason": "..."}]}"""

BLIND = RULES + """

Task: label each item on your own. You are NOT shown any existing labels. Use exactly one of the allowed values per
field (dates as YYYY-MM-DD or none). For notes, "first" means the first one in the text. Reply with JSON:
{"labels": [{"item_id": "...", "field": "...", "label": "..."}]}"""


def weekday(stamp: str) -> str:
    return dt.datetime.fromisoformat(stamp).strftime("%A %d %B %Y, %H:%M")


def persona_info(personas: dict, anchors: dict, key: str) -> dict:
    spec = personas[key]
    return {"people": [{k: p[k] for k in ("key", "display_name", "relation", "disambiguator")} for p in spec["people"]],
            "anchors": {a["name"]: a["date"] for a in anchors[key]}}


def strip_fact(fact: dict) -> dict:
    hidden = {"phrase_type", "people_surfaces", "person_surface", "counterpart_surface", "recommended_by_surface"}
    found = {k: v for k, v in fact.items() if k not in hidden}
    for key in ("date", "due_date"):
        if found.get(key):
            found[key] = f"{found[key]} ({dt.date.fromisoformat(found[key]):%A})"
    return found


def review(entries, personas, anchors, questions, corrections, shots) -> list[dict]:
    out = []
    for number, entry in enumerate(entries, start=1):
        gold = entry["gold"]
        payload = {"note_id": entry["id"], "recorded": weekday(entry["recorded_at"]), "text": entry["text"],
                   "persona": persona_info(personas, anchors, entry["persona"]),
                   "gold": {"mentions": gold["mentions"],
                            **{s: [strip_fact(f) for f in gold[s]] for s in verification.SECTIONS.values()}}}
        reply = annotator.ask(REVIEW, payload)
        out.append({"kind": "entry", "id": entry["id"], "persona": entry["persona"], "reply": reply})
        if number % 10 == 0:
            common.say(f"review entries {number}/{len(entries)} ({annotator.spent})")
    by_persona = {}
    for q in questions:
        by_persona.setdefault(q["persona"], []).append(q)
    for persona, items in by_persona.items():
        notes = [{"id": e["id"], "recorded": weekday(e["recorded_at"]), "text": e["text"]} for e in entries
                 if e["persona"] == persona]
        payload = {"persona": persona_info(personas, anchors, persona), "notes": notes,
                   "asked": weekday(items[0]["asked_at"]),
                   "questions": [{k: q[k] for k in ("id", "question", "type", "expected_route", "gold_answer",
                                                     "gold_entry_ids")} for q in items]}
        reply = annotator.ask(QUESTIONS, payload, max_tokens=6000)
        out.append({"kind": "questions", "id": persona, "persona": persona, "reply": reply})
        common.say(f"review questions {persona} ({annotator.spent})")
    facts = {f["id"]: (e, f) for e in entries for s in verification.SECTIONS.values() for f in e["gold"][s] if f.get("id")}
    small = []
    for c in corrections:
        entry, fact = facts.get(c["gold_target_fact"], (None, None))
        small.append({"id": c["id"], "kind": "correction", "user_says": c["input"], "asked": weekday(c["asked_at"]),
                      "target_fact": strip_fact(fact) if fact else None,
                      "target_note": entry["text"] if entry else None, "field": c["gold_field"],
                      "old_value": c["gold_old_value"], "new_value": c["gold_new_value"]})
    sources = {row.item: row for row in verification.screenshot_rows()}
    for shot in shots:
        parts = [p.strip() for p in sources[shot["id"]].source.split("|")]
        printed = {"title": parts[4], "date": parts[5].split("=")[0].strip(), "time": parts[6].split("=")[0].strip(),
                   "venue": parts[7], "other text": parts[8] if len(parts) > 8 else ""}
        small.append({"id": shot["id"], "kind": "screenshot", "printed_text": printed,
                      "uploaded": weekday(shot["uploaded_at"]), "gold": shot["gold"]})
    for start in range(0, len(small), 10):
        reply = annotator.ask(SMALL, {"items": small[start:start + 10]})
        out.append({"kind": "small", "id": f"batch{start // 10 + 1}", "persona": "", "reply": reply})
        common.say(f"review corrections and screenshots {start + 10}/{len(small)} ({annotator.spent})")
    return out


def disagreements(results: list[dict]) -> list[dict]:
    found = []

    def rows(value) -> list[dict]:  # the annotator sometimes returns a bare string instead of an object: skip it
        return [row for row in (value or []) if isinstance(row, dict)]

    for result in results:
        reply = result["reply"] if isinstance(result["reply"], dict) else {}
        for fact in rows(reply.get("facts")):
            if fact.get("verdict") == "incorrect":
                found.append({"item": fact.get("id"), "source": result["id"], **fact})
        if isinstance(reply.get("names"), dict) and reply["names"].get("verdict") == "incorrect":
            found.append({"item": f"{result['id']} names", "source": result["id"], **reply["names"]})
        for missing in rows(reply.get("missing")):
            found.append({"item": f"{result['id']} missing {missing.get('kind')}", "source": result["id"],
                          "verdict": "missing", "should_be": missing.get("what"), "reason": missing.get("reason")})
        for item in rows(reply.get("questions")) + rows(reply.get("items")):
            if item.get("verdict") == "incorrect":
                found.append({"item": item.get("id"), "source": result["id"], **item})
    return found


# ---------- The blind overlap ----------


def drafted_value(item: str, field: str, entries: dict, questions: dict, corrections: dict, shots: dict) -> str:
    if item in entries:
        gold = entries[item]["gold"]
        events, promises = gold["events"], gold["commitments"]
        directions = {c["direction"] for c in promises}
        return {
            "event_count": str(min(len(events), 3)),
            "first_event_modality": events[0]["modality"] if events else "none",
            "first_event_type": events[0]["event_type"] if events else "none",
            "first_event_date": (events[0]["date"] or "none") if events else "none",
            "commitment_direction": ("both" if len(directions) > 1 else next(iter(directions))) if directions else "none",
            "first_due_date": (promises[0]["due_date"] or "none") if promises else "none",
            "has_wish": "yes" if gold["wishes"] else "no",
            "has_yearly_date": "yes" if gold["important_dates"] else "no",
        }[field]
    if item in shots:
        gold = shots[item]["gold"]
        return {"category": gold["category"], "event_date": gold["date"] or "none"}[field]
    if item in questions:
        return {"type": questions[item]["type"], "route": questions[item]["expected_route"]}[field]
    correction = corrections[item]
    return {"target_entry": correction["gold_target_fact"].split(".")[0], "field": correction["gold_field"]}[field]


def blind(entries_list, questions_list, corrections_list, shots_list, personas, anchors) -> None:
    entries = {e["id"]: e for e in entries_list}
    questions = {q["id"]: q for q in questions_list}
    corrections = {c["id"]: c for c in corrections_list}
    shots = {s["id"]: s for s in shots_list}
    sources = {row.item: row for row in verification.screenshot_rows()}
    with (VERIFY / "labels_mustafa.csv").open(encoding="utf-8-sig", newline="") as handle:
        fields = [(row["item_id"], row["field"], row["allowed"]) for row in csv.DictReader(handle)]
    by_item: dict[str, list] = {}
    for item, field, allowed in fields:
        by_item.setdefault(item, []).append({"field": field, "allowed": allowed})

    labels = {}
    for item, wanted in by_item.items():
        if item in entries:
            e = entries[item]
            context = {"note_id": item, "recorded": weekday(e["recorded_at"]), "text": e["text"],
                       "anchors": {a["name"]: a["date"] for a in anchors[e["persona"]]}}
        elif item in shots:
            parts = [p.strip() for p in sources[item].source.split("|")]
            context = {"screenshot_id": item, "uploaded": weekday(shots[item]["uploaded_at"]),
                       "printed_text": {"title": parts[4], "date": parts[5].split("=")[0].strip(),
                                        "time": parts[6].split("=")[0].strip(), "venue": parts[7],
                                        "other": parts[8] if len(parts) > 8 else ""}}
        elif item in questions:
            q = questions[item]
            context = {"question_id": item, "question": q["question"], "asked": weekday(q["asked_at"]),
                       "notes": [{"id": x["id"], "recorded": weekday(x["recorded_at"]), "text": x["text"]}
                                 for x in entries_list if x["persona"] == q["persona"]],
                       "route_means": "sql = dates, counts, last seen, lists; rag = descriptive search; both = needs both"}
        else:
            c = corrections[item]
            context = {"correction_id": item, "user_says": c["input"], "asked": weekday(c["asked_at"]),
                       "notes": [{"id": x["id"], "recorded": weekday(x["recorded_at"]), "text": x["text"]}
                                 for x in entries_list if x["persona"] == c["persona"]]}
        reply = annotator.ask(BLIND, {"item": context, "fields": [{"item_id": item, **w} for w in wanted]})
        for label in reply.get("labels", []):
            labels[(label.get("item_id") or item, label.get("field"))] = str(label.get("label", "")).strip()

    for name, value_of in (("overlap_drafted.csv", lambda i, f: drafted_value(i, f, entries, questions, corrections, shots)),
                           ("overlap_annotator.csv", lambda i, f: labels.get((i, f), ""))):
        with (VERIFY / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["item_id", "field", "allowed", "label"])
            writer.writerows((i, f, a, value_of(i, f)) for i, f, a in fields)
    import kappa as kappa_script

    first = kappa_script.read(VERIFY / "overlap_drafted.csv")
    second = kappa_script.read(VERIFY / "overlap_annotator.csv")
    shared = sorted(first.keys() & second.keys())
    by_field: dict[str, list] = {}
    for item, field in shared:
        by_field.setdefault(field, []).append((first[item, field], second[item, field]))
    pooled = [(f"{f}:{a}", f"{f}:{b}") for f, pairs in by_field.items() for a, b in pairs]
    result = {
        "what": "inter-annotator agreement between two AI annotators: the drafted gold (Claude) and blind labels "
                f"from an independent model ({annotator.MODEL} on Groq). No human labels.",
        "annotator": annotator.MODEL, "date": dt.date.today().isoformat(), "items": len({i for i, _ in shared}),
        "labels": len(shared), "pooled_kappa": kappa_script.kappa(pooled),
        "pooled_agreement": sum(a == b for a, b in pooled) / len(pooled) if pooled else None,
        "by_field": {f: {"n": len(p), "kappa": kappa_script.kappa(p), "agreement": sum(a == b for a, b in p) / len(p)}
                     for f, p in sorted(by_field.items())},
        "disagreements": [{"item": i, "field": f, "drafted": first[i, f], "annotator": second[i, f]}
                          for i, f in shared if first[i, f] != second[i, f]],
    }
    (common.RESULTS / "label_agreement.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                                                          encoding="utf-8", newline="\n")
    common.say(f"blind labels: pooled kappa {result['pooled_kappa']:.3f}, agreement {result['pooled_agreement']:.1%} "
               f"on {result['labels']} labels -> eval/results/label_agreement.json ({annotator.spent})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("review", "blind", "all"))
    args = parser.parse_args()
    data = common.DATA
    entries = [json.loads(l) for l in (data / "extraction" / "test.jsonl").read_text(encoding="utf-8").splitlines() if l]
    questions = [json.loads(l) for l in (data / "qa" / "test.jsonl").read_text(encoding="utf-8").splitlines() if l]
    corrections = [json.loads(l) for l in (data / "corrections" / "test.jsonl").read_text(encoding="utf-8").splitlines() if l]
    shots = [json.loads(l) for l in (data / "screenshots" / "test.jsonl").read_text(encoding="utf-8").splitlines() if l]
    personas = {p["key"]: p for p in json.loads((data / "personas.json").read_text(encoding="utf-8"))["personas"]}
    anchors = json.loads((data / "anchors.json").read_text(encoding="utf-8"))

    if args.step in ("review", "all"):
        results = review(entries, personas, anchors, questions, corrections, shots)
        (VERIFY / "ai_review.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results),
                                                encoding="utf-8", newline="\n")
        found = disagreements(results)
        audit = {row.item: row.flags for row in verification.rows() if row.flags}
        lines = [f"# Annotator review ({annotator.MODEL}), to adjudicate", "",
                 f"{len(found)} disagreement(s) from the annotator; {len(audit)} item(s) flagged by audit_labels.py.", ""]
        for item in found:
            lines.append(f"- **{item['item']}** ({item.get('field') or item.get('verdict')}): should be "
                         f"`{item.get('should_be')}`. {item.get('reason')}")
        lines += ["", "## audit_labels.py flags", ""] + [f"- **{k}**: {' | '.join(v)}" for k, v in sorted(audit.items())]
        (VERIFY / "ai_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        common.say(f"{len(found)} disagreements -> eval/datasets/verify/ai_review.md ({annotator.spent})")
    if args.step in ("blind", "all"):
        blind(entries, questions, corrections, shots, personas, anchors)
    return 0


if __name__ == "__main__":
    sys.exit(main())
