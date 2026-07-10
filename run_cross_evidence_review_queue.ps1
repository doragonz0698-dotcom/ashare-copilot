param(
    [string]$Blockers = "",
    [string]$ActivityPlan = "",
    [string]$PostmarketReadiness = "",
    [string]$Output = "",
    [string]$Markdown = "",
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$Deps = Join-Path $ProjectRoot ".deps\qmt36"

if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
    throw "QMT Python not found: $QmtPython"
}

if (Test-Path -LiteralPath $Deps -PathType Container) {
    $env:PYTHONPATH = "$Deps;$env:PYTHONPATH"
}

$env:PYTHONIOENCODING = "utf-8"

$argsList = @("cross_evidence_review_queue.py")
if ($Blockers) {
    $argsList += @("--blockers", $Blockers)
}
if ($ActivityPlan) {
    $argsList += @("--activity-plan", $ActivityPlan)
}
if ($PostmarketReadiness) {
    $argsList += @("--postmarket-readiness", $PostmarketReadiness)
}
if ($Output) {
    $argsList += @("--output", $Output)
}
if ($Markdown) {
    $argsList += @("--markdown", $Markdown)
}
if ($Json) {
    $argsList += "--json"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
