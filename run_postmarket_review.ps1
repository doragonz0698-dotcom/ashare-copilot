param(
    [string]$Date = "",
    [string]$Plan = "",
    [string]$OutputDir = ".\reports\postmarket",
    [switch]$CollectActivity,
    [switch]$ConfirmReadAccount,
    [switch]$ArchiveActivity,
    [switch]$AutoUserdata,
    [int]$ActivityQueryTimeout = 20,
    [string]$ActivityStatusFile = ".\trading_activity_refresh_status.yaml",
    [switch]$SkipActivityReadinessGate,
    [string]$ActivityReadinessOutput = ".\reports\activity_failure\activity-readiness-latest.yaml",
    [string]$ActivityReadinessMarkdown = ".\reports\activity_failure\activity-readiness-latest.md",
    [switch]$AI,
    [switch]$RequireAI,
    [switch]$WriteMemory
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$Deps = Join-Path $ProjectRoot ".deps\qmt36"
$ActivityScript = Join-Path $ProjectRoot "run_activity_probe.ps1"
$ActivityReadinessScript = Join-Path $ProjectRoot "run_activity_readiness.ps1"

if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
    throw "QMT Python not found: $QmtPython"
}

if (Test-Path -LiteralPath $Deps -PathType Container) {
    $env:PYTHONPATH = "$Deps;$env:PYTHONPATH"
}

if ($CollectActivity) {
    if (-not $ConfirmReadAccount) {
        throw "CollectActivity requires -ConfirmReadAccount because it reads local QMT order/trade activity in read-only mode."
    }
    if (-not (Test-Path -LiteralPath $ActivityScript -PathType Leaf)) {
        throw "Missing script: $ActivityScript"
    }
    if (-not $SkipActivityReadinessGate -and -not (Test-Path -LiteralPath $ActivityReadinessScript -PathType Leaf)) {
        throw "Missing script: $ActivityReadinessScript"
    }
}

$argsList = @("postmarket_review.py", "--output-dir", $OutputDir)

if ($WriteMemory) {
    $AI = $true
    $RequireAI = $true
}

if ($Date) {
    $argsList += @("--date", $Date)
}

if ($Plan) {
    $argsList += @("--plan", $Plan)
}

if ($AI) {
    $argsList += "--ai"
}

if ($RequireAI) {
    $argsList += "--require-ai"
}

if ($WriteMemory) {
    $argsList += "--write-memory"
}

Push-Location $ProjectRoot
try {
    if ($CollectActivity) {
        $activityProbeAllowed = $true
        if (-not $SkipActivityReadinessGate) {
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ActivityReadinessScript --output $ActivityReadinessOutput --markdown $ActivityReadinessMarkdown
            if ($LASTEXITCODE -ne 0) {
                Write-Host "WARNING: activity readiness gate is not ready; skipping the long read-only order/trade probe for this postmarket review."
                Write-Host "Existing or missing activity evidence will remain visible as a review gap."
                $activityProbeAllowed = $false
            }
        }
        if ($activityProbeAllowed) {
            $activityArgs = @(
                "-ConfirmReadAccount",
                "-Export",
                "-QueryTimeout", [string]$ActivityQueryTimeout,
                "-StatusFile", $ActivityStatusFile
            )
            if ($ArchiveActivity) {
                $activityArgs += "-Archive"
            }
            if ($AutoUserdata) {
                $activityArgs += "-AutoUserdata"
            }
            & $ActivityScript @activityArgs
            if ($LASTEXITCODE -ne 0) {
                exit $LASTEXITCODE
            }
        }
    }
    & $QmtPython @argsList
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
