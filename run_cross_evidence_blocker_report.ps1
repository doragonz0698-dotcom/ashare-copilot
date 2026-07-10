param(
    [string]$Date = "",
    [string]$Plan = ""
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

$argsList = @("cross_evidence_blocker_report.py")
if ($Date) {
    $argsList += @("--date", $Date)
}
if ($Plan) {
    $argsList += @("--plan", $Plan)
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
