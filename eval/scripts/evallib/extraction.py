"""Extraction: zero-shot against few-shot (SPEC 11).

A predicted fact matches a gold fact one to one:
  mention         the same normalised name
  event           score >= 0.5 of (0.45 people overlap + 0.30 same date phrase + 0.25 description
                  similarity), and the descriptions, the phrase or the (non-empty) people really agree
  place           name similarity >= 0.8
  commitment      the same counterpart, and a similar description or the same due phrase
  wish            the same person, and item similarity >= 0.6
  important_date  the same person and kind
  status_update   description similarity >= 0.35
Attributes (modality, type, direction, phrase) are scored on matched facts only.
"""

import datetime as dt

from evallib import common, predictions

from rapidfuzz import fuzz

from app.schemas import Extraction
from app.services import dates, extract, identity, ingest

VERSIONS = {"zero_shot": extract.ZERO_SHOT_VERSION, "few_shot": extract.PROMPT_VERSION}
TYPES = ("mentions", "events", "places", "commitments", "wishes", "important_dates", "status_updates")


def squash(text) -> str:
    return " ".join((text or "").casefold().strip(" .,!?").split())


def similar(a, b) -> float:
    return fuzz.token_set_ratio(squash(a), squash(b)) / 100 if a and b else 0.0


def same_phrase(a, b) -> bool:
    return squash(a) == squash(b)


def names(values) -> set[str]:
    return {identity.normalise_alias(v) for v in values if v and identity.is_name(v)}


def same_name(a, b) -> bool:
    return names([a]) == names([b])


def wording(gold: dict, found: dict) -> float:
    return max(similar(gold["description"], found["description"]), similar(gold["description"], found["source_span"]))


def score(kind: str, gold: dict, found: dict) -> float:
    if kind == "mentions":
        return float(same_name(gold["surface_text"], found["surface_text"]))
    if kind == "places":
        value = similar(gold["name"], found["name"])
        return value if value >= 0.8 else 0
    if kind == "wishes":
        value = similar(gold["item"], found["item"])
        return value if value >= 0.6 and same_name(gold["person_surface"], found["person"]) else 0
    if kind == "important_dates":
        if gold["kind"] != found["kind"] or not same_name(gold["person_surface"], found["person"]):
            return 0
        return 1 if same_phrase(gold["date_phrase"], found["date_phrase"]) else 0.7
    if kind == "status_updates":
        value = wording(gold, found)
        return value if value >= 0.35 else 0
    if kind == "commitments":
        value, phrase = wording(gold, found), same_phrase(gold["date_phrase"], found.get("date_phrase"))
        if not same_name(gold["counterpart_surface"], found.get("counterpart")):
            return 0
        if value >= 0.4 or (phrase and gold["date_phrase"]):
            return 0.6 * max(value, 0.1) + 0.4 * phrase
        return 0

    wanted, got = names(gold["people_surfaces"]), names(found["people"])
    overlap = len(wanted & got) / len(wanted | got) if wanted | got else 1.0
    phrase, value = same_phrase(gold["date_phrase"], found.get("date_phrase")), wording(gold, found)
    total = 0.45 * overlap + 0.30 * phrase + 0.25 * value
    agrees = value >= 0.45 or (phrase and gold["date_phrase"]) or (wanted and wanted == got)
    return total if total >= 0.5 and agrees else 0


def match(kind: str, gold: list[dict], found: list[dict]) -> list[tuple[int, int]]:
    ranked = sorted(
        ((score(kind, g, f), i, j) for i, g in enumerate(gold) for j, f in enumerate(found)), key=lambda r: -r[0]
    )
    used_gold, used_found, pairs = set(), set(), []
    for value, i, j in ranked:
        if value > 0 and i not in used_gold and j not in used_found:
            pairs.append((i, j))
            used_gold.add(i)
            used_found.add(j)
    return pairs


def brief(kind: str, fact: dict) -> str:
    for key in ("description", "item", "name", "surface_text", "date_phrase"):
        if fact.get(key):
            return f"{kind}: {fact[key]}"
    return kind


def grade(system: str, entries: list[dict], outputs: dict[str, dict]) -> tuple[dict, list[dict]]:
    counts = {kind: [0, 0, 0] for kind in TYPES}
    checks: dict[str, list[bool]] = {}
    failures, empty, all_right = [], [], []

    def check(name: str, passed: bool) -> bool:
        checks.setdefault(name, []).append(passed)
        return passed

    for entry in entries:
        output, gold = outputs.get(entry["id"]), entry["gold"]
        if output is None:
            failures.append(common.failure(entry["id"], system, "schema_invalid", got="no valid extraction"))
            output = {kind: [] for kind in TYPES}
        before = len(failures)
        for kind in TYPES:
            wanted, got = gold[kind], output[kind]
            if kind == "mentions":
                # one mention per name is the contract, so repeats of a name are one
                got = list({squash(m["surface_text"]): m for m in got}.values())
            pairs = match(kind, wanted, got)
            counts[kind][0] += len(pairs)
            counts[kind][1] += len(got) - len(pairs)
            counts[kind][2] += len(wanted) - len(pairs)
            for i, fact in enumerate(wanted):
                if i not in {p[0] for p in pairs}:
                    failures.append(common.failure(entry["id"], system, f"missed_{kind}", brief(kind, fact), "", entry["text"]))
            for j, fact in enumerate(got):
                if j not in {p[1] for p in pairs}:
                    failures.append(common.failure(entry["id"], system, f"extra_{kind}", "", brief(kind, fact), entry["text"]))
            for i, j in pairs:
                _attributes(system, kind, entry, wanted[i], got[j], check, failures)
        if not any(gold[kind] for kind in TYPES if kind != "mentions"):
            empty.append(not any(output[kind] for kind in TYPES if kind != "mentions"))
        all_right.append(len(failures) == before)

    metrics = {
        "by_type": {kind: common.prf(*counts[kind]) for kind in TYPES},
        "micro": common.prf(*[sum(counts[kind][n] for kind in TYPES) for n in range(3)]),
        "micro_facts_only": common.prf(*[sum(counts[kind][n] for kind in TYPES if kind != "mentions") for n in range(3)]),
        **{name: common.rate(values) for name, values in checks.items()},
        "zero_fact_entries_left_empty": common.rate(empty),
        "entries_fully_correct": common.rate(all_right),
    }
    f1s = [m["f1"] for m in metrics["by_type"].values() if m["f1"] is not None]
    metrics["macro_f1"] = common.ratio(sum(f1s), len(f1s))
    return metrics, failures


def _attributes(system: str, kind: str, entry: dict, gold: dict, found: dict, check, failures: list) -> None:
    wrong = lambda name, want, got: failures.append(common.failure(entry["id"], system, name, want, got, entry["text"]))
    if kind == "events":
        check("modality_accuracy_llm_alone", found["modality"] == gold["modality"])
        modality = ingest.event_modality(found["modality"], found["source_span"])  # what the app would store
        if not check("modality_accuracy", modality == gold["modality"]):
            wrong("wrong_modality", gold["modality"], modality)
        # A label marked ambiguous in the gold accepts its second reading too (VERIFICATION_LOG.md).
        types = [gold["event_type"], *gold.get("ambiguous", {}).get("event_type", [])]
        check("event_type_accuracy_strict", found["event_type"] == gold["event_type"])  # first reading only
        if not check("event_type_accuracy", found["event_type"] in types):
            wrong("wrong_event_type", gold["event_type"], found["event_type"])
        if not check("event_people_accuracy", names(found["people"]) == names(gold["people_surfaces"])):
            wrong("wrong_event_people", gold["people_surfaces"], found["people"])
    if kind == "commitments" and not check("direction_accuracy", found["direction"] == gold["direction"]):
        wrong("wrong_direction", gold["direction"], found["direction"])
    if kind in ("events", "commitments", "important_dates"):
        if not check("date_phrase_exact", same_phrase(gold.get("date_phrase"), found.get("date_phrase"))):
            wrong("wrong_date_phrase", gold.get("date_phrase") or "", found.get("date_phrase") or "")
        if kind != "important_dates":
            # The phrase as extracted, resolved by code: what the user would see on review.
            recorded = dt.datetime.fromisoformat(entry["recorded_at"])
            modality = ingest.event_modality(found.get("modality", ""), found["source_span"])
            prefer = "future"
            if kind == "events":
                prefer = ingest.event_direction(modality, found["source_span"], entry["text"])
            day = dates.resolve(found.get("date_phrase"), recorded, prefer, _anchors(entry["persona"])).date
            field = "date" if kind == "events" else "due_date"
            wants = [gold[field], *gold.get("ambiguous", {}).get(field, [])]
            check("date_end_to_end", (day.isoformat() if day else None) in wants)
            check("date_end_to_end_strict", (day.isoformat() if day else None) == gold[field])  # first reading only


_ANCHORS: dict[str, list] = {}


def _anchors(persona: str) -> list:
    if not _ANCHORS:
        from evallib.dates_eval import anchor_objects

        _ANCHORS.update(anchor_objects())
    return _ANCHORS[persona]


def predicted(store, entry: dict, version: str, offline: bool) -> tuple[Extraction | None, dict]:
    """The stored extraction for this text and prompt, or a new one (D76)."""
    key = {"input_hash": predictions.digest(entry["text"]), "model": predictions.shipped_model(),
           "prompt_version": f"{version}@{predictions.digest(extract.system_prompt(version))[:12]}"}
    record = store.get(entry["id"], **key)
    failed = record and record["used"]["error"] not in (None, "InvalidExtraction")  # a request error, not an answer
    if not record or (failed and not offline):
        if offline:
            raise predictions.Missing(f"no stored extraction for {entry['id']}")
        found, used = common.attempt(lambda: extract.extract(entry["text"], version=version))
        output = found.model_dump(mode="json") if isinstance(found, Extraction) else None
        record = store.put(entry["id"], output, used, **key)
    if record["prediction"] is None:
        return None, record["used"]
    # The grounding checks need the text, as when the output was first validated.
    return Extraction.model_validate(record["prediction"], context={"raw_text": entry["text"]}), record["used"]


def run(offline: bool = False) -> dict:
    every = common.load("extraction")
    gathered, done = {}, len(every)
    for system, version in VERSIONS.items():
        outputs, spent = {}, []
        first_time = []
        store = predictions.Store("extraction", system)
        for number, entry in enumerate(every, start=1):
            try:
                found, used = predicted(store, entry, version, offline)
            except common.QuotaExhausted:
                done = min(done, number - 1)
                break
            spent.append(used)
            tries = [c for c in used["calls"] if c["kind"] == "extract"]
            if used["error"] in (None, "InvalidExtraction"):
                first_time.append(bool(tries) and tries[0]["ok"])
            if isinstance(found, Extraction):
                outputs[entry["id"]] = found.model_dump(mode="json")
            if number % 20 == 0:
                common.say(f"extraction {system}: {number}/{len(every)}")
        gathered[system] = (outputs, spent, first_time)
    if not done:
        return {"status": "blocked", "reason": "the daily quota ran out before any entry", "failures": []}

    # Both prompts are scored on the same entries, or the comparison means nothing.
    entries = every[:done]
    systems, failures = {}, []
    for system, version in VERSIONS.items():
        outputs, spent, first_time = gathered[system]
        outputs = {e["id"]: outputs[e["id"]] for e in entries if e["id"] in outputs}
        spent, first_time = spent[:done], first_time[:done]
        down = {e["id"] for e, used in zip(entries, spent, strict=True) if used["error"] not in (None, "InvalidExtraction")}
        metrics, wrong = grade(system, [e for e in entries if e["id"] not in down], outputs)
        failures += wrong
        failures += [common.failure(item, system, "request_failed") for item in sorted(down)]
        systems[system] = {
            "prompt_version": version,
            **metrics,
            "schema_valid_first_try": common.rate(first_time),
            "schema_valid_after_retry": common.rate(e["id"] in outputs for e in entries if e["id"] not in down),
            "by_language": {
                language: grade(system, [e for e in entries if e["language"] == language and e["id"] not in down], outputs)[0]["micro"]
                for language in ("en", "mixed")
            },
            "performance": common.performance(spent),
            "outputs": outputs,
        }
    result = {"status": "ok", "n": done, "systems": systems, "failures": failures}
    if done < len(every):
        result |= {
            "status": "incomplete",
            "reason": f"the daily quota ran out. Both prompts are scored on the same first {done} of {len(every)} "
            "entries, in persona order. Rerun to finish (cached calls are free).",
        }
    return result
