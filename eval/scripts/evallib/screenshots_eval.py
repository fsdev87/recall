"""Screenshots: Gemini vision against OCR + the text LLM (SPEC 11). Fields are scored as the app would store them."""

import datetime as dt
import re

from evallib import common, predictions
from evallib.dates_eval import anchor_objects

from rapidfuzz import fuzz

from app.services import dates, ocr, vision
from app.services.suggestions import EVENT_CATEGORIES

FIELDS = ("category", "title", "date", "time", "venue")


def plain(text) -> str:
    text = (text or "").casefold().replace("→", " to ").replace("&", " and ")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def same_text(gold, got) -> bool:
    if not gold or not got:
        return not gold and not got
    a, b = plain(gold), plain(got)
    return fuzz.ratio(a, b) >= 85 or (fuzz.token_set_ratio(a, b) >= 95 and len(b) >= 0.6 * len(a))


def stored(reading: vision.Reading, item: dict, anchors: list) -> dict:
    fields = reading.fields
    is_event = fields.category in EVENT_CATEGORIES
    uploaded = dt.datetime.fromisoformat(item["uploaded_at"])
    day = dates.resolve_printed(fields.date_text if is_event else None, uploaded, anchors).date
    at = dates.resolve_printed_time(fields.time_text) if is_event else None
    return {
        "category": fields.category,
        "title": fields.title,
        "date": day.isoformat() if day else None,
        "time": at.isoformat("minutes") if at else None,
        "venue": fields.venue,
        "date_text": fields.date_text,
        "time_text": fields.time_text,
    }


def predicted(store, item: dict, engine: str, offline: bool) -> tuple[vision.Reading | None, dict]:
    """The stored reading of these image bytes with this engine and prompt, or a new one (D76)."""
    path = common.ROOT / item["image_path"]
    prompt = vision.VLM_PROMPT if engine == "vlm" else vision.OCR_PROMPT
    key = {"input_hash": predictions.file_digest(path), "model": predictions.shipped_model(),
           "prompt_version": predictions.prompt_version(prompt, extra=engine)}
    record = store.get(item["id"], **key)
    if not record or (record["used"]["error"] and not offline):  # a failed request is asked again
        if offline:
            raise predictions.Missing(f"no stored reading for {item['id']}")
        reading, used = common.attempt(lambda: vision.read(path, engine=engine))
        output = None if reading is None else {"fields": reading.fields.model_dump(mode="json"), "text": reading.text,
                                               "engine": reading.engine, "prompt_version": reading.prompt_version}
        record = store.put(item["id"], output, used, **key)
    if (output := record["prediction"]) is None:
        return None, record["used"]
    fields = vision.Screenshot.model_validate(output["fields"])
    return vision.Reading(fields, output["text"], output["engine"], output["prompt_version"]), record["used"]


def run(offline: bool = False) -> dict:
    items, anchors = common.load("screenshots"), anchor_objects()
    systems, failures, stopped = {}, [], []
    for system, engine in (("vlm", "vlm"), ("ocr_llm", "ocr")):
        rows, spent = [], []
        store = predictions.Store("screenshots", system)
        for number, item in enumerate(items, start=1):
            try:
                reading, used = predicted(store, item, engine, offline)
            except common.QuotaExhausted:
                stopped.append(f"{system} stopped after {number - 1} of {len(items)}")
                break
            spent.append(used)
            if used["error"]:
                failures.append(common.failure(item["id"], system, "request_failed", got=used["error"]))
                continue
            got, gold = stored(reading, item, anchors[item["persona"]]), item["gold"]
            right = {}
            for name in FIELDS:
                textual = name in ("title", "venue")
                right[name] = same_text(gold[name], got[name]) if textual else gold[name] == got[name]
                if not right[name]:
                    kind = f"wrong_{name}"
                    if name in ("date", "time") and got[f"{name}_text"] and not got[name]:
                        kind = f"{name}_not_resolved"
                    detail = f"{item['layout']}/{item['effect']} read={got.get(f'{name}_text', '') or ''}"
                    failures.append(common.failure(item["id"], system, kind, gold[name] or "none", got[name] or "none", detail))
            rows.append({**item, "got": got, "right": right})
            if number % 10 == 0:
                common.say(f"screenshots {system}: {number}/{len(items)}")
        if not rows:
            continue
        events = [r for r in rows if r["gold"]["category"] in EVENT_CATEGORIES]
        systems[system] = {
            "engine": ocr.engine_name() + " + LLM" if engine == "ocr" else "Gemini vision",
            "category_accuracy": common.rate(r["right"]["category"] for r in rows),
            "field_accuracy": {name: common.rate(r["right"][name] for r in rows) for name in FIELDS[1:]},
            "field_accuracy_events": {name: common.rate(r["right"][name] for r in events) for name in FIELDS[1:]},
            "all_fields_right": common.rate(all(r["right"].values()) for r in rows),
            "recipe_given_event": common.rate(
                r["got"]["category"] in EVENT_CATEGORIES for r in rows if r["gold"]["category"] == "recipe"
            ),
            "by_effect": {
                effect: common.rate(all(r["right"].values()) for r in rows if r["effect"] == effect)
                for effect in sorted({r["effect"] for r in rows})
            },
            "performance": common.performance(spent),
            "items": [{"id": r["id"], "got": r["got"], "right": r["right"]} for r in rows],
        }
    result = {"status": "ok", "n": len(items), "systems": systems, "failures": failures}
    if stopped:
        status = "incomplete" if systems else "blocked"
        result |= {"status": status, "reason": "the daily quota ran out: " + ", ".join(stopped)}
    return result
