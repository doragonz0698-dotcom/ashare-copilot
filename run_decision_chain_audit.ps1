param(
    [switch]$Json,
    [switch]$Strict,
    [switch]$Direct,
    [double]$Timeout = 12,
    [string]$BaseUrl = "http://127.0.0.1:8765"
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
    "decision_chain_audit.py",
    "--base-url", $BaseUrl,
    "--timeout", "$Timeout"
)

if ($Json) {
    $argsList += "--json"
}

if ($Strict) {
    $argsList += "--strict"
}

if ($Direct) {
    $argsList += "--direct"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
