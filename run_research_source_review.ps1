param(
    [switch]$AI,
    [switch]$RequireAI,
    [switch]$UpdateResearchNotes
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
if (-not $env:OPENAI_REASONING_EFFORT) {
    $env:OPENAI_REASONING_EFFORT = "low"
}
if (-not $env:OPENAI_MAX_OUTPUT_TOKENS) {
    $env:OPENAI_MAX_OUTPUT_TOKENS = "7000"
}
if (-not $env:OPENAI_REQUEST_TIMEOUT_SECONDS) {
    $env:OPENAI_REQUEST_TIMEOUT_SECONDS = "180"
}

$argsList = @("research_source_review.py")
if ($AI) {
    $argsList += "--ai"
}
if ($RequireAI) {
    $argsList += "--require-ai"
}
if ($UpdateResearchNotes) {
    $argsList += "--update-research-notes"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
