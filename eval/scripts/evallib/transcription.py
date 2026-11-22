"""Transcription: WER and CER of whisper-large-v3 against turbo (SPEC 11). Needs the team's recordings."""

import re

from evallib import common

from app.services import transcribe

MODELS = ("whisper-large-v3", "whisper-large-v3-turbo")


def normalise(text: str) -> str:
    """Case and punctuation don't count. Spelling, Roman Urdu included, does."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold().replace("’", "").replace("'", "")).split())


def scores(rows: list[dict]) -> dict:
    import jiwer

    references = [row["reference"] for row in rows]
    heard = [row["hypothesis"] for row in rows]
    if not rows:
        return {"n": 0}
    return {"n": len(rows), "wer": jiwer.wer(references, heard), "cer": jiwer.cer(references, heard)}


def run() -> dict:
    items = common.load("transcription")
    missing = [item["id"] for item in items if not (common.ROOT / item["audio_path"]).is_file()]
    if missing:
        common.say(f"transcription skipped: {len(missing)} of {len(items)} recordings are not there yet")
        return {
            "status": "skipped",
            "reason": f"{len(missing)} of {len(items)} recordings are missing. Record them with "
            "eval/datasets/transcription/scripts_*.md, then run eval/scripts/run_after_recordings.",
            "missing": missing,
            "failures": [],
        }

    systems, failures = {}, []
    for model in MODELS:
        rows, spent = [], []
        for item in items:
            path = common.ROOT / item["audio_path"]
            text, used = common.attempt(lambda: transcribe.transcribe(path, model=model))
            spent.append(used)
            if used["error"]:
                failures.append(common.failure(item["id"], model, "request_failed", got=used["error"]))
                continue
            row = {**item, "reference": normalise(item["reference"]), "hypothesis": normalise(text)}
            rows.append(row)
            if row["reference"] != row["hypothesis"] and scores([row])["wer"] > 0.2:
                kind = f"high_wer_{item['language']}_{item['noise']}"
                failures.append(common.failure(item["id"], model, kind, row["reference"], row["hypothesis"]))
        systems[model] = {
            "overall": scores(rows),
            **{
                f"by_{key}": {value: scores([r for r in rows if r[key] == value]) for value in sorted({r[key] for r in rows})}
                for key in ("language", "noise", "speaker", "style")
            },
            "performance": common.performance(spent),
            "items": [{"id": row["id"], "hypothesis": row["hypothesis"]} for row in rows],
        }
    return {"status": "ok", "n": len(items), "systems": systems, "failures": failures}
