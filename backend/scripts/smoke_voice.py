"""Smoke test of POST /entries/voice with a synthetic voice. Not evaluation data (SPEC 11 uses real speakers).

    pip install -r requirements-dev.txt
    python scripts/smoke_voice.py [--api https://...]

The entry it creates is deleted again, without being committed.
"""

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pyttsx3

from scripts.seed import api_client, ok

SPOKEN = "I met Ali yesterday. I will send him the notes by Friday."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api")
    args = parser.parse_args()
    api = api_client(args.api)

    with tempfile.TemporaryDirectory(prefix="recall-voice-", ignore_cleanup_errors=True) as folder:
        audio = Path(folder) / "note.wav"
        engine = pyttsx3.init()
        engine.setProperty("rate", 160)
        engine.save_to_file(SPOKEN, str(audio))
        engine.runAndWait()
        data = audio.read_bytes()

    entry = ok(api.post("/entries/voice", files={"audio": ("note.wav", data, "audio/wav")}))
    try:
        page = ok(api.get(f"/entries/{entry['id']}/review"))
        played = api.get(f"/entries/{entry['id']}/audio")
        results = {
            "transcribed": "friday" in (entry["raw_text"] or "").lower(),
            "waiting for review": entry["status"] == "review",
            "commitment found": len(entry["commitments"]) == 1,
            "nothing confirmed": all(f["status"] == "pending" for f in entry["events"] + entry["commitments"]),
            "audio plays back": played.status_code == 200 and played.content == data,
            "review has the audio url": bool(page["audio_url"]),
        }
        print("transcript:", entry["raw_text"])
        for what, passed in results.items():
            print("PASS" if passed else "FAIL", what)
        return 0 if all(results.values()) else 1
    finally:
        ok(api.delete(f"/entries/{entry['id']}"))


if __name__ == "__main__":
    sys.exit(main())
