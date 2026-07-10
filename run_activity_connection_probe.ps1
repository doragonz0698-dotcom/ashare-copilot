param(
    [string]$Userdata = "D:\DFZQxtqmt_client_real_win64\userdata_mini",
    [switch]$AutoUserdata,
    [int]$ConnectRetries = 3,
    [double]$RetryDelay = 0.2,
    [int]$ConnectTimeout = 3,
    [string]$Output = ".\reports\activity_failure\activity-connection-probe-latest.yaml",
    [string]$Markdown = ".\reports\activity_failure\activity-connection-probe-latest.md"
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

Push-Location $ProjectRoot
try {
    $argsList = @(
        (Join-Path $ProjectRoot "activity_connection_probe.py"),
        "--userdata", $Userdata,
        "--connect-retries", "$ConnectRetries",
        "--retry-delay", "$RetryDelay",
        "--connect-timeout", "$ConnectTimeout",
        "--output", $Output,
        "--markdown", $Markdown
    )
    if ($AutoUserdata) {
        $argsList += "--auto-userdata"
    }
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
