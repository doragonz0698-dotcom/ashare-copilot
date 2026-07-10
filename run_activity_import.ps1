param(
    [string]$InputDir = ".\qmt_exports",
    [string[]]$Orders = @(),
    [string[]]$Trades = @(),
    [string]$Output = ".\trading_activity_snapshot.yaml",
    [string]$StatusFile = ".\trading_activity_refresh_status.yaml",
    [switch]$Archive,
    [string]$ArchiveDir = ".\reports\activity",
    [string]$AccountLabel = "qmt_gui_export",
    [string]$AccountType = "STOCK",
    [string]$Encoding = "",
    [string]$Delimiter = "",
    [switch]$DryRun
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
    "activity_import.py",
    "--input-dir", $InputDir,
    "--output", $Output,
    "--status-file", $StatusFile,
    "--account-label", $AccountLabel,
    "--account-type", $AccountType,
    "--archive-dir", $ArchiveDir
)

foreach ($item in $Orders) {
    if ($item) {
        $argsList += @("--orders", $item)
    }
}

foreach ($item in $Trades) {
    if ($item) {
        $argsList += @("--trades", $item)
    }
}

if ($Encoding) {
    $argsList += @("--encoding", $Encoding)
}

if ($Delimiter) {
    $argsList += @("--delimiter", $Delimiter)
}

if ($Archive) {
    $argsList += "--archive"
}

if ($DryRun) {
    $argsList += "--dry-run"
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
