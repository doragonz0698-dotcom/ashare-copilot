param(
    [string]$Date = "",
    [switch]$ConfirmReadAccount,
    [switch]$AutoUserdata,
    [string]$Userdata = "D:\DFZQxtqmt_client_real_win64\userdata_mini",
    [int]$AccountIndex = 1,
    [string]$AccountType = "STOCK",
    [int]$QueryTimeout = 60,
    [switch]$AllowBeforeClose,
    [switch]$Force,
    [switch]$ReportOnly,
    [string]$ActivityStatusFile = ".\trading_activity_refresh_status.yaml"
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

$PlanScript = Join-Path $ProjectRoot "daily_activity_archive_plan.py"
$ReadinessScript = Join-Path $ProjectRoot "run_activity_readiness.ps1"
$ProbeScript = Join-Path $ProjectRoot "run_activity_probe.ps1"
$IndexScript = Join-Path $ProjectRoot "run_activity_archive_index.ps1"
$EvidenceScript = Join-Path $ProjectRoot "run_activity_evidence_report.ps1"
$FailureScript = Join-Path $ProjectRoot "run_activity_failure_report.ps1"
$HistoricalContractScript = Join-Path $ProjectRoot "run_historical_activity_contract_report.ps1"
$RecoveryScript = Join-Path $ProjectRoot "run_activity_recovery_plan.ps1"

Push-Location $ProjectRoot
try {
    $planArgs = @($PlanScript)
    if ($Date) {
        $planArgs += @("--date", $Date)
    }
    if ($AllowBeforeClose) {
        $planArgs += "--allow-before-close"
    }

    & $QmtPython @planArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    if ($ReportOnly -or -not $ConfirmReadAccount) {
        Write-Host "Daily activity archive plan written. No account activity was read."
        Write-Host "To run the confirmed read-only archive after readiness is ready, add -ConfirmReadAccount."
        exit 0
    }

    $jsonArgs = @($PlanScript)
    if ($Date) {
        $jsonArgs += @("--date", $Date)
    }
    if ($AllowBeforeClose) {
        $jsonArgs += "--allow-before-close"
    }
    $jsonArgs += "--json"
    $jsonText = & $QmtPython @jsonArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    $plan = ($jsonText -join "`n") | ConvertFrom-Json

    if (-not $plan.timing.archive_window_open -and -not $Force) {
        Write-Host "Archive window is not open yet; skipping read-only activity probe."
        Write-Host "Use -AllowBeforeClose or -Force only for an intentional manual maintenance run."
        exit 0
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ReadinessScript
    $readinessCode = $LASTEXITCODE
    if ($readinessCode -ne 0 -and -not $Force) {
        Write-Host "Activity readiness is not ready; skipping the long read-only order/trade probe."
        Write-Host "Missing activity remains an evidence gap, not proof of no orders or no trades."
        exit 0
    }

    $probeArgs = @(
        "-ConfirmReadAccount",
        "-AccountIndex", [string]$AccountIndex,
        "-AccountType", $AccountType,
        "-Userdata", $Userdata,
        "-QueryTimeout", [string]$QueryTimeout,
        "-StatusFile", $ActivityStatusFile,
        "-Export",
        "-Archive"
    )
    if ($AutoUserdata) {
        $probeArgs += "-AutoUserdata"
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ProbeScript @probeArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $IndexScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    $evidenceArgs = @()
    if ($Date) {
        $evidenceArgs += @("--date", $Date)
    }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $EvidenceScript @evidenceArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $FailureScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $HistoricalContractScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $RecoveryScript
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    & $QmtPython @planArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
