param(
    [switch]$ConfirmReadAccount,
    [int]$AccountIndex = 1,
    [string]$AccountType = "STOCK",
    [string]$Userdata = "D:\DFZQxtqmt_client_real_win64\userdata_mini",
    [switch]$AutoUserdata,
    [int]$ConnectRetries = 3,
    [double]$RetryDelay = 0.4,
    [int]$QueryTimeout = 20,
    [string]$StatusFile = ".\trading_activity_refresh_status.yaml",
    [switch]$Export,
    [string]$Output = ".\trading_activity_snapshot.yaml",
    [switch]$Archive,
    [string]$ArchiveDir = ".\reports\activity"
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
    "activity_probe.py",
    "--userdata", $Userdata,
    "--account-index", "$AccountIndex",
    "--account-type", $AccountType,
    "--connect-retries", "$ConnectRetries",
    "--retry-delay", "$RetryDelay",
    "--query-timeout", "$QueryTimeout",
    "--status-file", $StatusFile
)

if ($ConfirmReadAccount) {
    $argsList += "--confirm-read-account"
}

if ($AutoUserdata) {
    $argsList += "--auto-userdata"
}

if ($Export) {
    $argsList += @("--export", $Output)
}

if ($Archive) {
    $argsList += @("--archive", "--archive-dir", $ArchiveDir)
}

Push-Location $ProjectRoot
try {
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
