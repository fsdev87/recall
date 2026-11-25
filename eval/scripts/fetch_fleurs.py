"""Fetch the transcription test set: 25 English and 25 Urdu clips of real read speech from Google FLEURS.

    python eval/scripts/fetch_fleurs.py

Streams each language's test archive from Hugging Face and stops after the first 25 clips that have a transcript,
so it reads about 10 to 15 MB per language instead of the whole archive (290 MB and 150 MB). Writes:
  eval/datasets/transcription/public/<lang>/<file>.wav   the clips (git-ignored audio)
  eval/datasets/transcription/public/test.jsonl          id, language, audio_path, reference
  eval/datasets/transcription/public/SOURCES.md          dataset, split, license and the clip ids
Code-mixed Urdu/English is not in FLEURS and is not evaluated in A3 (planned for A4).
"""

import csv
import io
import json
import sys
import tarfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "eval" / "datasets" / "transcription" / "public"
BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"
LANGUAGES = {"en_us": "en", "ur_pk": "ur"}
PER_LANGUAGE = 25
HEADERS = {"User-Agent": "recall-eval/1.0"}


def transcripts(lang: str) -> dict[str, dict]:
    text = httpx.get(f"{BASE}/{lang}/test.tsv", headers=HEADERS, follow_redirects=True, timeout=60).raise_for_status().text
    rows = {}
    for row in csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
        # id, file name, raw transcription, normalised transcription, phonemes, samples, gender
        if len(row) >= 4:
            rows[row[1]] = {"fleurs_id": row[0], "raw": row[2], "normalised": row[3],
                            "gender": row[6] if len(row) > 6 else ""}
    return rows


def fetch(lang: str) -> list[dict]:
    wanted = transcripts(lang)
    folder = OUT / lang
    folder.mkdir(parents=True, exist_ok=True)
    found, read = [], 0
    with httpx.stream("GET", f"{BASE}/{lang}/audio/test.tar.gz", headers=HEADERS, follow_redirects=True,
                      timeout=120) as response:
        response.raise_for_status()

        class Stream(io.RawIOBase):  # tarfile reads from this until we stop
            def __init__(self):
                self.chunks, self.buffer = response.iter_bytes(1 << 16), b""

            def readable(self):
                return True

            def readinto(self, target):
                nonlocal read
                while not self.buffer:
                    try:
                        self.buffer = next(self.chunks)
                    except StopIteration:
                        return 0
                    read += len(self.buffer)
                size = min(len(target), len(self.buffer))
                target[:size], self.buffer = self.buffer[:size], self.buffer[size:]
                return size

        with tarfile.open(fileobj=io.BufferedReader(Stream()), mode="r|gz") as archive:
            for member in archive:
                name = Path(member.name).name
                if not member.isfile() or name not in wanted:
                    continue
                (folder / name).write_bytes(archive.extractfile(member).read())
                info = wanted[name]
                found.append({"id": f"{lang}-{Path(name).stem}", "language": LANGUAGES[lang], "fleurs_id": info["fleurs_id"],
                              "file": name, "audio_path": f"eval/datasets/transcription/public/{lang}/{name}",
                              "reference": info["raw"], "gender": info["gender"]})
                if len(found) == PER_LANGUAGE:
                    break
    print(f"{lang}: {len(found)} clips, read {read / 1e6:.1f} MB of the archive")
    return found


def main() -> int:
    clips = []
    for lang in LANGUAGES:
        clips += fetch(lang)
    (OUT / "test.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in clips), encoding="utf-8",
                                    newline="\n")
    lines = ["# Transcription test set: sources", "",
             "Real read speech, not recorded by us and not synthetic. Used only to compare `whisper-large-v3` with",
             "`whisper-large-v3-turbo` on Groq.", "",
             "| | |", "|---|---|",
             "| Dataset | Google FLEURS (Conneau et al., 2022), https://huggingface.co/datasets/google/fleurs |",
             "| Split | `test` |",
             "| Languages | `en_us` (English, US) and `ur_pk` (Urdu, Pakistan), 25 clips each |",
             "| Selection | the first 25 clips of each test archive that have a transcript, in archive order (no cherry-picking) |",
             "| License | CC BY 4.0 (dataset card) |",
             "| Reference | the `raw_transcription` column; scoring ignores case and punctuation |",
             "| How fetched | `eval/scripts/fetch_fleurs.py` streams the archive and stops after 25 clips |", "",
             "Not covered: code-mixed Urdu/English speech (the way our users talk) is not in FLEURS and is **not",
             "evaluated in A3**. It is planned for A4.", "",
             "## Clip ids", "", "| id | FLEURS id | file | language |", "|---|---|---|---|"]
    lines += [f"| {c['id']} | {c['fleurs_id']} | {c['file']} | {c['language']} |" for c in clips]
    (OUT / "SOURCES.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    total = sum(p.stat().st_size for p in OUT.rglob("*.wav"))
    print(f"wrote {len(clips)} clips ({total / 1e6:.1f} MB) and SOURCES.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
