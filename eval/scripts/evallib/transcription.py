"""Transcription: WER and CER of whisper-large-v3 against turbo on Groq (SPEC 11, D84).

The test set is real read speech from Google FLEURS: 25 English (en_us) and 25 Urdu (ur_pk) test clips, fetched by
eval/scripts/fetch_fleurs.py (sources and license in eval/datasets/transcription/public/SOURCES.md). We did not
record any audio, and no synthetic or TTS audio is used. Code-mixed Urdu/English is not evaluated in A3.
"""

import json
import re

from evallib import common

from app.services import transcribe

MODELS = ("whisper-large-v3", "whisper-large-v3-turbo")
PUBLIC = common.DATA / "transcription" / "public"
LANGUAGE_NAMES = {"en": "English", "ur": "Urdu"}


def normalise(text: str) -> str:
    """Case and punctuation don't count (Urdu's ۔ and ، included). Spelling does."""
    text = text.casefold().replace("’", "").replace("'", "")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def scores(rows: list[dict]) -> dict:
    import jiwer

    if not rows:
        return {"n": 0}
    references = [row["reference"] for row in rows]
    heard = [row["hypothesis"] or "-" for row in rows]
    return {"n": len(rows), "wer": jiwer.wer(references, heard), "cer": jiwer.cer(references, heard)}


def run() -> dict:
    path = PUBLIC / "test.jsonl"
    if not path.exists():
        return {"status": "skipped", "reason": "run eval/scripts/fetch_fleurs.py first", "failures": []}
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [item["id"] for item in items if not (common.ROOT / item["audio_path"]).is_file()]
    if missing:
        return {"status": "skipped", "reason": f"{len(missing)} clips are missing: run eval/scripts/fetch_fleurs.py",
                "failures": []}

    systems, failures = {}, []
    for model in MODELS:
        rows, spent = [], []
        for item in items:
            audio = common.ROOT / item["audio_path"]
            text, used = common.attempt(lambda: transcribe.transcribe(audio, model=model))
            spent.append(used)
            if used["error"]:
                failures.append(common.failure(item["id"], model, "request_failed", got=used["error"]))
                continue
            row = {**item, "reference": normalise(item["reference"]), "hypothesis": normalise(text or "")}
            rows.append(row)
            if row["reference"] != row["hypothesis"] and scores([row])["wer"] > 0.2:
                failures.append(common.failure(item["id"], model, f"high_wer_{item['language']}", row["reference"],
                                               row["hypothesis"]))
        systems[model] = {
            "overall": scores(rows),
            "by_language": {lang: scores([r for r in rows if r["language"] == lang]) for lang in sorted({r["language"] for r in rows})},
            "performance": common.performance(spent),
            "items": [{"id": row["id"], "language": row["language"], "hypothesis": row["hypothesis"]} for row in rows],
        }
    return {"status": "ok", "n": len(items), "dataset": "Google FLEURS test, 25 en_us + 25 ur_pk",
            "scope": "Real read speech. Code-mixed Urdu/English is not evaluated in A3 (planned for A4).",
            "systems": systems, "failures": failures}
