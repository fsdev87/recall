# Run once a day after the Gemini free quota resets (13:00 in Pakistan; 12:00 while the US is on
# daylight time). Uses GEMINI_EVAL_API_KEY only, and stops at the daily budget.
#
#   powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1
#   powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1 -Budget 300
#
# Order: (a) Q&A on the agent, (b) the sql_only and rag_only baselines, (c) corrections on the shipped
# model, (d) any other unfinished component, (e) latency re-timing with what is left. Then it regrades
# everything from the stored predictions, writes eval/results/results.md and rebuilds the slides.
# Commit eval/predictions/ and eval/results/ afterwards so the answers are not lost.

param([int]$Budget = 450)

# Not "Stop": Windows PowerShell 5.1 turns any line Python writes to stderr (a warning) into a fatal error
# under 2>&1. Exit codes are checked instead.
$ErrorActionPreference = "Continue"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "backend\.venv is missing: create it and install backend/requirements-dev.txt first" }

$log = Join-Path $root ("eval\.cache\daily_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".log")
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
Write-Host "Log: $log"

# The evaluation exits with 1 when the budget stops it, which is the normal case, so carry on regardless.
& $python eval/scripts/run_eval.py daily --budget $Budget 2>&1 | Tee-Object -FilePath $log
Write-Host "`n== regrading from stored predictions (no API calls)"
& $python eval/scripts/rescore.py 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { throw "rescore.py failed, see $log" }
Write-Host "`n== slides"
& $python eval/slides/make_slides.py 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { throw "make_slides.py failed, see $log" }
Write-Host "`nDone. Read eval/results/results.md, then commit eval/predictions and eval/results."
