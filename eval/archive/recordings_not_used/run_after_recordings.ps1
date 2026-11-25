# After the 60 recordings are in eval/datasets/transcription/audio/:
#   powershell -File eval/scripts/run_after_recordings.ps1
# Runs the transcription evaluation, then regenerates results.md and the slides.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

$py = "python"
if (Test-Path "backend\.venv\Scripts\python.exe") { $py = "backend\.venv\Scripts\python.exe" }

$missing = 0
foreach ($line in [System.IO.File]::ReadAllLines((Resolve-Path "eval\datasets\transcription\test.jsonl").Path)) {
    if (-not $line.Trim()) { continue }
    $item = $line | ConvertFrom-Json
    $stem = [System.IO.Path]::ChangeExtension($item.audio_path, $null).TrimEnd(".")
    $found = @(".webm", ".wav", ".m4a", ".mp3", ".ogg", ".flac") | Where-Object { Test-Path "$stem$_" }
    if (-not $found) { $missing++ }
}
if ($missing -gt 0) {
    Write-Host "$missing recordings are still missing. See eval/datasets/transcription/scripts_*.md"
    exit 0
}

& $py eval/scripts/run_eval.py transcription
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $py eval/slides/make_slides.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Done. Check eval/results/results.md and eval/slides/eval_results.pptx, then commit them."
