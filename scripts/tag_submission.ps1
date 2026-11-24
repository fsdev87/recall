# Tag the commit you submit for Assignment 3 as "a3-submission" and push the tag. Run it on submission day,
# after the last daily run, the number sync and demo_reset.py (docs/submission/SUBMISSION.md):
#
#   powershell -ExecutionPolicy Bypass -File scripts/tag_submission.ps1
#
# It refuses unless you are on main, the working tree is clean, main matches GitHub, and every CI workflow
# for this commit finished green. It never force-pushes and never moves an existing tag.

$ErrorActionPreference = "Continue"
$tag = "a3-submission"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))

function Stop-With($message) { Write-Host "Not tagged: $message" -ForegroundColor Red; exit 1 }

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") { Stop-With "you are on '$branch', switch to main first" }

$dirty = git status --porcelain
if ($dirty) { Stop-With "the working tree has uncommitted changes:`n$dirty" }

git fetch --quiet origin main --tags
$here = (git rev-parse HEAD).Trim()
$there = (git rev-parse origin/main).Trim()
if ($here -ne $there) { Stop-With "main is not the same as GitHub's main: pull or push first" }

if (git tag --list $tag) { Stop-With "the tag $tag already exists (on $(git rev-list -n 1 $tag)). Tags are not moved." }

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Stop-With "the GitHub CLI (gh) is needed to check CI" }
$runs = gh run list --commit $here --json name,status,conclusion | ConvertFrom-Json
if (-not $runs) {
    Write-Host "No CI run for this commit (a docs-only commit runs none). Checking the last run of each workflow on main."
    $runs = gh run list --branch main --limit 20 --json name,status,conclusion,headSha | ConvertFrom-Json |
        Group-Object name | ForEach-Object { $_.Group | Select-Object -First 1 }
}
$waiting = $runs | Where-Object { $_.status -ne "completed" }
if ($waiting) { Stop-With "CI is still running: $($waiting.name -join ', ')" }
$failed = $runs | Where-Object { $_.conclusion -ne "success" }
if ($failed) { Stop-With "CI is not green: $(($failed | ForEach-Object { "$($_.name)=$($_.conclusion)" }) -join ', ')" }

git tag -a $tag -m "Assignment 3 submission" $here
if ($LASTEXITCODE -ne 0) { Stop-With "git tag failed" }
git push origin $tag
if ($LASTEXITCODE -ne 0) { Stop-With "pushing the tag failed (the tag exists locally: git tag -d $tag to undo)" }
Write-Host "Tagged $here as $tag and pushed it. Repository link for the submission:" -ForegroundColor Green
Write-Host "https://github.com/fsdev87/recall/tree/$tag"
