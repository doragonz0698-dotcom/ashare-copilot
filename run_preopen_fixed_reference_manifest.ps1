param(
    [string]$Date = "",
    [string]$OutputDir = ".\reports\preopen",
    [switch]$Json,
    [switch]$Strict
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

$argsList = @(
    "preopen_fixed_reference_manifest.py",
    "--output-dir", $OutputDir
)

if ($Date) {
    $argsList += @("--date", $Date)
}

if ($Json) {
    $argsList += "--json"
}

if ($Strict) {
    $argsList += "--strict"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
