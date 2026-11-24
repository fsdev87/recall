#!/usr/bin/env bash
# After the 60 recordings are in eval/datasets/transcription/audio/:
#   bash eval/scripts/run_after_recordings.sh
# Runs the transcription evaluation, then regenerates results.md and the slides.
set -euo pipefail
cd "$(dirname "$0")/../.."

PY=python
for candidate in backend/.venv/Scripts/python.exe backend/.venv/bin/python; do
  if [ -x "$candidate" ]; then PY="$candidate"; break; fi
done

missing=0
while IFS= read -r path; do
  stem="${path%.*}"; found=0
  for ext in webm wav m4a mp3 ogg flac; do [ -f "$stem.$ext" ] && found=1; done
  [ "$found" = 1 ] || missing=$((missing + 1))
done < <(grep -o '"audio_path": *"[^"]*"' eval/datasets/transcription/test.jsonl | sed 's/.*: *"//; s/"$//')
if [ "$missing" -gt 0 ]; then
  echo "$missing recordings are still missing. See eval/datasets/transcription/scripts_*.md"
  exit 0
fi

"$PY" eval/scripts/run_eval.py transcription
"$PY" eval/slides/make_slides.py
echo "Done. Check eval/results/results.md and eval/slides/eval_results.pptx, then commit them."
