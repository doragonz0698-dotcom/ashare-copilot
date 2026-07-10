param(
    [int]$Interval = 120,
    [int]$QueryTimeout = 20,
    [int]$OuterTimeout = 30,
    [string]$StatusFile = ".\trading_activity_refresh_status.yaml",
    [string]$Output = ".\trading_activity_snapshot.yaml",
    [string]$LogDir = ".\logs",
    [string]$GuiExportDir = "",
    [ValidateSet("fallback", "always", "prefer")]
    [string]$GuiExportMode = "fallback"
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
    "activity_poll_sidecar.py",
    "--interval", "$Interval",
    "--query-timeout", "$QueryTimeout",
    "--outer-timeout", "$OuterTimeout",
    "--status-file", $StatusFile,
    "--output", $Output,
    "--log-dir", $LogDir
)

if ($GuiExportDir) {
    $argsList += @("--gui-export-dir", $GuiExportDir, "--gui-export-mode", $GuiExportMode)
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
