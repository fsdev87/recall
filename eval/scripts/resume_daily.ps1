# The one command to run each day after the Gemini free quota resets (13:00 in Pakistan; 12:00 while the
# US is on daylight time). See DAILY.md.
#
#   powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1
#   powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1 -Budget 300 -NoPush
#   ... -LogDir eval\results\logs -LatencySample 30 -Final     (Friday's last run, see STATUS.md)
#
# -LatencySample N  time latency on a fixed N-question sample, labelled as a sample everywhere (D85)
# -Final            regrade every component at the end, then tag the submission (scripts/tag_submission.ps1)
#
# 1. Applies the label fixes in eval/datasets/verify/<name>.xlsx, if anyone filled them (no API calls).
# 2. Spends up to -Budget requests per model on GEMINI_EVAL_API_KEY, in this order: Q&A on the agent, the
#    sql_only and rag_only baselines, corrections on the shipped model, anything else unfinished, then latency
#    re-timing with what is left.
# 3. Regrades from the stored predictions (no API calls): every component if labels changed, otherwise only
#    the ones a daily run can change. Writes eval/results/results.md.
# 4. Rebuilds the slides, copies the numbers into docs/UNDERSTAND.md and the proposal, rebuilds its docx/pdf.
# 5. Commits eval/predictions, eval/results, eval/slides, the label files and docs, and pushes (unless -NoPush).
#    It only adds those paths, pulls with rebase first and never force-pushes.

param([int]$Budget = 450, [switch]$NoPush, [string]$LogDir = "eval\.cache", [int]$LatencySample = 0, [switch]$Final)

# Not "Stop": Windows PowerShell 5.1 turns any line Python writes to stderr (a warning) into a fatal error
# under 2>&1. Exit codes are checked instead.
$ErrorActionPreference = "Continue"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "backend\.venv is missing: create it and install backend/requirements-dev.txt first" }

$log = Join-Path $root (Join-Path $LogDir ("daily_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".log"))
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
Write-Host "Log: $log"
function Step($title) { Write-Host "`n== $title" -ForegroundColor Cyan; Add-Content -Path $log -Value "`n== $title" }

# Two runs at once would share the budget ledger and the gold memory: wait for an earlier run to end (at most 3 h).
for ($i = 0; $i -lt 180; $i++) {
    $other = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
        Where-Object { $_.CommandLine -like "*run_eval.py*" -or $_.CommandLine -like "*rescore.py*" }
    if (-not $other) { break }
    if ($i -eq 0) { Write-Host "Another evaluation is still running (pid $($other.ProcessId -join ', ')): waiting for it." }
    Start-Sleep -Seconds 60
}

$ledger = Join-Path $root "eval\datasets\verify\applied.jsonl"
$before = if (Test-Path $ledger) { (Get-Content $ledger).Count } else { 0 }
Step "1. label fixes from the verification sheets"
& $python eval/scripts/apply_verification.py --no-rescore 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { Write-Host "Label fixes were NOT applied (see above); the rest of the run continues." -ForegroundColor Yellow }
$after = if (Test-Path $ledger) { (Get-Content $ledger).Count } else { 0 }
$labelsChanged = $after -gt $before

Step "2. evaluation, up to $Budget requests per model"
# It exits with 1 when the budget stops it, which is the normal case, so carry on regardless.
$sample = if ($LatencySample -gt 0) { @("--latency-sample", "$LatencySample") } else { @() }
& $python eval/scripts/run_eval.py daily --budget $Budget @sample 2>&1 | Tee-Object -FilePath $log -Append

Step "3. regrading from stored predictions (no API calls)"
if ($labelsChanged -or $Final) {
    Write-Host "Labels changed today: regrading every component (about 50 minutes)."
    & $python eval/scripts/rescore.py 2>&1 | Tee-Object -FilePath $log -Append
} else {
    & $python eval/scripts/rescore.py --only "qa,corrections,extraction,screenshots,dates" 2>&1 | Tee-Object -FilePath $log -Append
}
if ($LASTEXITCODE -ne 0) { throw "rescore.py failed, see $log" }

Step "4. slides, guide and proposal"
& $python eval/slides/make_slides.py 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { throw "make_slides.py failed, see $log" }
& $python eval/scripts/sync_numbers.py 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { Write-Host "sync_numbers.py failed (see the log); results.md and the slides are still updated." -ForegroundColor Yellow }

Step "5. commit and push"
$paths = @("eval/predictions", "eval/results", "eval/slides", "eval/datasets", "eval/generate", "docs/UNDERSTAND.md",
           "docs/proposal/proposal.md", "docs/proposal/proposal.docx", "docs/proposal/proposal.pdf")
git add -- $paths
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) {
    Write-Host "Nothing changed, nothing to commit."
} else {
    $message = "eval: daily run $(Get-Date -Format 'yyyy-MM-dd')" + $(if ($labelsChanged) { ", with label fixes" } else { "" })
    git commit -q -m $message
    if ($NoPush) {
        Write-Host "Committed, not pushed (-NoPush). Push when ready: git pull --rebase; git push"
    } else {
        git pull --rebase --autostash -q
        if ($LASTEXITCODE -ne 0) { throw "git pull --rebase failed: resolve it, then git push" }
        git push -q
        if ($LASTEXITCODE -ne 0) { throw "git push failed: run git push yourself" }
        Write-Host "Committed and pushed: $message"
    }
}
if ($Final -and -not $NoPush) {
    Step "6. tag the submission"
    # The push above starts CI, and the tag script refuses while CI runs: wait for it (at most 25 minutes).
    $head = (git rev-parse HEAD).Trim()
    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Seconds 60
        $running = gh run list --commit $head --json status | ConvertFrom-Json | Where-Object { $_.status -ne "completed" }
        if (-not $running) { break }
        Write-Host "waiting for CI on $($head.Substring(0, 7)) ($($i + 1) min)"
    }
    & powershell -ExecutionPolicy Bypass -File scripts/tag_submission.ps1 2>&1 | Tee-Object -FilePath $log -Append
}
Write-Host "`nDone. Read eval/results/results.md: the 'left to do' lines in the log say what tomorrow covers." -ForegroundColor Green
