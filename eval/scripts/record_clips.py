"""Record the transcription test set, one note at a time (HOW_TO_RECORD.md).

    python eval/scripts/record_clips.py --speaker mustafa
    python eval/scripts/record_clips.py --speaker aleena
    python eval/scripts/record_clips.py --speaker mustafa --redo p1-07     # record one note again

For each of your 30 notes it shows the noise setting, the speaking style and the exact words. Press Enter to
start, Enter to stop, then play it back, redo it, or keep it. Kept notes are saved as
eval/datasets/transcription/audio/<id>.webm (Opus, through ffmpeg if it is installed) or <id>.wav otherwise.
Notes already saved are skipped, so you can stop with q and carry on later.

Needs only `pip install sounddevice soundfile` (about 4 MB, both in backend/requirements-dev.txt).
"""

import argparse
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "eval" / "datasets" / "transcription"
AUDIO = FOLDER / "audio"
RATE = 48_000
SUFFIXES = (".webm", ".wav", ".m4a", ".mp3", ".ogg", ".flac")


def instructions(speaker: str) -> dict[str, dict]:
    """The style line and the noise paragraph of each note, from scripts_<speaker>.md."""
    text = (FOLDER / f"scripts_{speaker}.md").read_text(encoding="utf-8")
    found, noise_help, noise = {}, "", ""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if heading := re.match(r"## Noise: (\S+)", line):
            noise = heading[1]
            paragraph = []
            for follow in lines[index + 1:]:
                if follow.startswith("#"):
                    break
                if follow.strip():
                    paragraph.append(follow.strip())
            noise_help = " ".join(paragraph)
        elif note := re.match(r"### `([\w-]+)\.\w+`", line):
            style = next((l.strip().strip("*") for l in lines[index + 1:index + 4] if l.strip().startswith("*")), "")
            found[note[1]] = {"noise": noise, "noise_help": noise_help, "style_help": style}
    return found


def saved(item_id: str) -> Path | None:
    return next((AUDIO / f"{item_id}{s}" for s in SUFFIXES if (AUDIO / f"{item_id}{s}").is_file()), None)


def record() -> np.ndarray:
    frames: queue.Queue = queue.Queue()

    def collect(data, _frames, _time, status):
        frames.put(data.copy())

    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=collect):
        input("  recording... press Enter to stop ")
    chunks = []
    while not frames.empty():
        chunks.append(frames.get())
    return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype="float32")


def level(audio: np.ndarray) -> str:
    if not len(audio):
        return "nothing was recorded"
    peak = float(np.max(np.abs(audio)))
    seconds = len(audio) / RATE
    if peak > 0.99:
        return f"{seconds:.1f} s, CLIPPED: move back from the microphone and redo"
    if peak < 0.05:
        return f"{seconds:.1f} s, very quiet: move closer or speak up, then redo"
    return f"{seconds:.1f} s, level ok"


def save(item_id: str, audio: np.ndarray) -> Path:
    AUDIO.mkdir(parents=True, exist_ok=True)
    for old in AUDIO.glob(f"{item_id}.*"):
        old.unlink()
    if ffmpeg := shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "note.wav"
            sf.write(wav, audio, RATE)
            target = AUDIO / f"{item_id}.webm"
            done = subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "libopus", "-b:a", "48k",
                                   str(target)], capture_output=True, text=True)
            if done.returncode == 0:
                return target
            print(f"  ffmpeg could not make webm ({done.stderr.strip()[:120]}), saving wav instead")
    target = AUDIO / f"{item_id}.wav"
    sf.write(target, audio, RATE)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--speaker", required=True, choices=("mustafa", "aleena"))
    parser.add_argument("--redo", help="one note id to record again, e.g. p1-07")
    args = parser.parse_args()

    items = [json.loads(line) for line in (FOLDER / "test.jsonl").read_text(encoding="utf-8").splitlines() if line]
    mine = [item for item in items if item["speaker"] == args.speaker]
    if args.redo:
        mine = [item for item in mine if item["id"] == args.redo]
        if not mine:
            sys.exit(f"{args.redo} is not one of {args.speaker}'s notes")
    help_for = instructions(args.speaker)
    try:
        device = sd.query_devices(kind="input")["name"]
    except Exception:
        sys.exit("No microphone found. Plug one in or allow microphone access in Windows privacy settings.")
    todo = [item for item in mine if args.redo or not saved(item["id"])]
    print(f"Microphone: {device}. {len(mine) - len(todo)} of {len(mine)} already recorded, {len(todo)} to go.\n")

    noise_shown = None
    for number, item in enumerate(todo, start=1):
        info = help_for.get(item["id"], {})
        if info.get("noise") != noise_shown:
            noise_shown = info.get("noise")
            print("=" * 72)
            print(f"NOISE: {noise_shown}. {info.get('noise_help', '')}")
            print("=" * 72)
        print(f"\n[{number}/{len(todo)}] {item['id']}   ({info.get('style_help') or item['style']})")
        print(f"\n    {item['reference']}\n")
        while True:
            answer = input("  Enter = start recording, s = skip, q = quit: ").strip().lower()
            if answer == "q":
                print("Stopped. Run the same command later to carry on.")
                return 0
            if answer == "s":
                break
            audio = record()
            print(f"  {level(audio)}")
            while True:
                choice = input("  p = play back, r = redo, Enter = keep and go on: ").strip().lower()
                if choice == "p":
                    sd.play(audio, RATE)
                    sd.wait()
                    continue
                break
            if choice == "r":
                continue
            if not len(audio):
                print("  nothing to keep, try again")
                continue
            print(f"  saved {save(item['id'], audio).relative_to(ROOT)}")
            break

    left = [item["id"] for item in mine if not saved(item["id"])]
    print(f"\nDone for now. {len(mine) - len(left)} of {len(mine)} of your notes are recorded."
          + (f" Still missing: {', '.join(left)}" if left else " All of yours are in."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
