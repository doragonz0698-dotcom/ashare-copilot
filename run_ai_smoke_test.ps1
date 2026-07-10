param(
    [switch]$ConfirmAICall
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
if (-not $env:OPENAI_SMOKE_MODEL) {
    $env:OPENAI_SMOKE_MODEL = "gpt-5.4-mini"
}
if (-not $env:OPENAI_REASONING_EFFORT) {
    $env:OPENAI_REASONING_EFFORT = "low"
}
if (-not $env:OPENAI_MAX_OUTPUT_TOKENS) {
    $env:OPENAI_MAX_OUTPUT_TOKENS = "6000"
}
if (-not $env:OPENAI_REQUEST_TIMEOUT_SECONDS) {
    $env:OPENAI_REQUEST_TIMEOUT_SECONDS = "180"
}

$argsList = @("ai_smoke_test.py")
if ($ConfirmAICall) {
    $argsList += "--confirm-ai-call"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
