"""Transcription: WER and CER of whisper-large-v3 against turbo on Groq (SPEC 11, D84).

The test set is real read speech from Google FLEURS: 25 English (en_us) and 25 Urdu (ur_pk) test clips, fetched by
eval/scripts/fetch_fleurs.py (sources and license in eval/datasets/transcription/public/SOURCES.md). We did not
record any audio, and no synthetic or TTS audio is used. Code-mixed Urdu/English is not evaluated in A3.
"""

import json
import re
import unicodedata

from evallib import common

from app.services import transcribe

MODELS = ("whisper-large-v3", "whisper-large-v3-turbo")
PUBLIC = common.DATA / "transcription" / "public"
LANGUAGE_NAMES = {"en": "English", "ur": "Urdu"}


def normalise(text: str) -> str:
    """Case, punctuation and diacritics don't count (Urdu's ۔ and ، included). Spelling does.

    Diacritics (Unicode Mn marks such as Urdu's zer, pesh and shadd) are dropped, as Whisper's own normaliser does:
    FLEURS references often carry them, Whisper rarely writes them, and the punctuation rule below would otherwise
    split a word at each mark (D86).
    """
    text = unicodedata.normalize("NFKC", text.casefold().replace("’", "").replace("'", ""))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def script(text: str) -> str:
    """The script most letters are in: "urdu" (Arabic letters), "hindi" (Devanagari) or "latin"."""
    counts = {"urdu": 0, "hindi": 0, "latin": 0}
    for char in text:
        if char.isalpha():
            name = unicodedata.name(char, "")
            counts["urdu" if name.startswith("ARABIC") else "hindi" if name.startswith("DEVANAGARI") else "latin"] += 1
    return max(counts, key=counts.get) if any(counts.values()) else "none"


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
            row = {**item, "reference": normalise(item["reference"]), "hypothesis": normalise(text or ""),
                   "script": script(text or "")}
            rows.append(row)
            if item["language"] == "ur" and row["script"] != "urdu":
                # Whisper is not told the language (the app sends none), so it sometimes writes Urdu speech in
                # Hindi script. Every such word counts as wrong: this is what the shipped app would store.
                failures.append(common.failure(item["id"], model, f"wrong_script_{row['script']}", row["reference"],
                                               row["hypothesis"]))
            elif row["reference"] != row["hypothesis"] and scores([row])["wer"] > 0.2:
                failures.append(common.failure(item["id"], model, f"high_wer_{item['language']}", row["reference"],
                                               row["hypothesis"]))
        systems[model] = {
            "overall": scores(rows),
            "by_language": {lang: scores([r for r in rows if r["language"] == lang]) for lang in sorted({r["language"] for r in rows})},
            "urdu_by_script": {name: scores([r for r in rows if r["language"] == "ur" and (r["script"] == "urdu") == wanted])
                               for name, wanted in (("written in Urdu script", True), ("written in another script", False))},
            "performance": common.performance(spent),
            "items": [{"id": row["id"], "language": row["language"], "script": row["script"], "hypothesis": row["hypothesis"]}
                      for row in rows],
        }
    return {"status": "ok", "n": len(items), "dataset": "Google FLEURS test, 25 en_us + 25 ur_pk",
            "scope": "Real read speech. Whisper gets no language hint, as in the app. Code-mixed Urdu/English is not "
                     "evaluated in A3 (planned for A4).",
            "systems": systems, "failures": failures}
