# How to record your 30 notes (about 40 minutes each)

You need: a laptop with a microphone (a phone headset is fine), a quiet room for the first third, and the
places the script asks for (a fan, a café or a busy room) for the rest.

## Once

From the repo root, in PowerShell:

```powershell
backend\.venv\Scripts\Activate.ps1
```

```powershell
pip install sounddevice soundfile
```

(Both are already in `backend/requirements-dev.txt`. They are about 4 MB together.) ffmpeg is optional: with it
the notes are saved as `.webm`, without it as `.wav`. Both work.

## Each sitting

```powershell
python eval/scripts/record_clips.py --speaker mustafa
```

(Aleena uses `--speaker aleena`.)

For each note the tool shows:

- the **noise** setting for the group of notes (quiet room, fan on, café...), once when the group starts;
- the **style** (tell it as a story, rush, correct yourself mid-sentence...);
- the **exact words**. Read them exactly, including the Roman Urdu and the self-corrections.

Then:

1. **Enter** to start recording, **Enter** to stop.
2. It tells you the length and whether the level is fine, too quiet or clipped.
3. **p** plays it back, **r** records it again, **Enter** keeps it and moves on.
4. **s** skips a note (come back later), **q** quits. Running the command again carries on where you stopped.

To redo one note later:

```powershell
python eval/scripts/record_clips.py --speaker mustafa --redo p1-07
```

## Rules

- One take per note, no editing afterwards, no noise added in software: the noise must be real.
- If you slip on a word, press **r** and record it again.
- Audio is git-ignored. Share the `eval/datasets/transcription/audio/` folder privately (a zip on a drive).

## When both of you are done

Put all 60 files in `eval/datasets/transcription/audio/` on one laptop, then:

```powershell
powershell -File eval/scripts/run_after_recordings.ps1
```

This runs the transcription evaluation (Groq, not Gemini), updates `results.md` and the slides.
