param(
    [string]$DashboardUrl = "http://127.0.0.1:8765",
    [string]$Date = "",
    [string]$OutputDir = ".\reports\holding_plan",
    [switch]$Direct,
    [switch]$AI,
    [switch]$RequireAI,
    [switch]$LocalReferenceOnly,
    [switch]$AllowDraftOverwriteOfficial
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

$argsList = @(
    "holding_plan_snapshot.py",
    "--dashboard-url", $DashboardUrl,
    "--output-dir", $OutputDir
)

if ($Date) {
    $argsList += @("--date", $Date)
}

if ($Direct) {
    $argsList += "--direct"
}

if ($AI) {
    $argsList += "--ai"
}

if ($RequireAI) {
    $argsList += "--require-ai"
}

if ($LocalReferenceOnly) {
    $argsList += "--local-reference-only"
}

if ($AllowDraftOverwriteOfficial) {
    $argsList += "--allow-draft-overwrite-official"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
