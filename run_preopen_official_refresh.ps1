param(
    [string]$Date = "",
    [string]$OutputDir = ".\reports\preopen",
    [switch]$ConfirmOfficialRefresh,
    [switch]$RefreshHoldings,
    [switch]$ConfirmReadAccount,
    [int]$AccountIndex = 1,
    [string]$Userdata = "D:\DFZQxtqmt_client_real_win64\userdata_mini",
    [string]$HoldingsSnapshot = ".\holdings_snapshot.yaml",
    [switch]$SkipPostmarketDraft
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$Deps = Join-Path $ProjectRoot ".deps\qmt36"
$PositionsProbeScript = Join-Path $ProjectRoot "run_positions_probe.ps1"
$HoldingsRefreshStatus = Join-Path $ProjectRoot "reports\preopen\holdings-refresh-latest.json"

if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
    throw "QMT Python not found: $QmtPython"
}

if (Test-Path -LiteralPath $Deps -PathType Container) {
    $env:PYTHONPATH = "$Deps;$env:PYTHONPATH"
}

$env:PYTHONIOENCODING = "utf-8"

if ($RefreshHoldings) {
    if (-not $ConfirmReadAccount) {
        throw "RefreshHoldings requires -ConfirmReadAccount because it reads local QMT account/position data in read-only mode."
    }
    if (-not (Test-Path -LiteralPath $PositionsProbeScript -PathType Leaf)) {
        throw "Missing script: $PositionsProbeScript"
    }
}

function Invoke-Step {
    param(
        [string]$Title,
        [scriptblock]$Command
    )
    Write-Host ""
    Write-Host "== $Title =="
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Title failed with exit code $LASTEXITCODE"
    }
}

function Write-HoldingsRefreshStatus {
    param(
        [string]$Status,
        [string]$Message,
        [int]$ExitCode = 0
    )
    $statusDir = Split-Path -Parent $HoldingsRefreshStatus
    if (-not (Test-Path -LiteralPath $statusDir -PathType Container)) {
        New-Item -ItemType Directory -Path $statusDir | Out-Null
    }
    $chinaNow = [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId((Get-Date), "China Standard Time").ToString("yyyy-MM-dd HH:mm:ss")
    $payload = [ordered]@{
        generated_at = $chinaNow
        time_zone_label = "China Mainland time / Beijing time"
        status = $Status
        message = $Message
        exit_code = $ExitCode
        read_only = $true
        queries_holdings_asset_positions = $true
        queries_orders_or_trades = $false
        calls_ai = $false
        broker_action = $false
        blocks_official_account_plan = ($Status -ne "success")
    }
    $payload | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $HoldingsRefreshStatus -Encoding UTF8
}

Push-Location $ProjectRoot
try {
    $holdingsRefreshFailed = $false
    $holdingsRefreshExitCode = 0
    $holdingsRefreshMessage = ""

    if ($RefreshHoldings) {
        try {
            Invoke-Step "Refresh read-only QMT holdings snapshot" {
                powershell.exe -NoProfile -ExecutionPolicy Bypass -File $PositionsProbeScript --confirm-read-account --userdata $Userdata --account-index $AccountIndex --export $HoldingsSnapshot
            }
            Write-HoldingsRefreshStatus -Status "success" -Message "Read-only QMT holdings snapshot refreshed." -ExitCode 0
        }
        catch {
            $holdingsRefreshFailed = $true
            $holdingsRefreshExitCode = if ($LASTEXITCODE) { [int]$LASTEXITCODE } else { 4 }
            $holdingsRefreshMessage = $_.Exception.Message
            Write-HoldingsRefreshStatus -Status "failed" -Message $holdingsRefreshMessage -ExitCode $holdingsRefreshExitCode
            Write-Host ""
            Write-Host "Read-only holdings refresh failed; continuing to refresh the preopen control report."
        }
    }

    $controlArgs = @(
        "preopen_control_report.py",
        "--output-dir", $OutputDir,
        "--json"
    )
    if ($Date) {
        $controlArgs += @("--date", $Date)
    }

    $controlJson = & $QmtPython @controlArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Preopen control report failed with exit code $LASTEXITCODE"
    }
    $control = $controlJson | ConvertFrom-Json
    $resolvedDate = $control.trading_date
    if (-not $resolvedDate) {
        throw "Preopen control report did not return a trading_date."
    }

    $readiness = $control.readiness
    Write-Host "Preopen status for $resolvedDate"
    Write-Host ("overall={0}; official_account_plan={1}; local_reference={2}; holdings_cash={3}" -f `
        $control.overall_status, `
        $readiness.official_account_plan_status, `
        $readiness.schema_ready_local_reference_status, `
        $readiness.holdings_cash_status)

    if (-not $ConfirmOfficialRefresh) {
        Write-Host ""
        Write-Host "Check-only mode. To regenerate official AI artifacts after holdings quality is ready, rerun with -ConfirmOfficialRefresh."
        if ($holdingsRefreshFailed) {
            Write-Host "Latest read-only holdings refresh failed; the control report was still refreshed with the failure status."
            exit $holdingsRefreshExitCode
        }
        exit 0
    }

    if ($holdingsRefreshFailed) {
        Write-Host ""
        Write-Host "Blocked before AI: the requested read-only holdings refresh failed."
        Write-Host "No OpenAI call was made, and no official holding-plan artifact was overwritten."
        exit $holdingsRefreshExitCode
    }

    if ($readiness.holdings_cash_status -ne "ready") {
        Write-Host ""
        Write-Host "Blocked before AI: current holdings/cash/sellable-share quality is not ready."
        Write-Host "No OpenAI call was made, and no official holding-plan artifact was overwritten."
        Write-Host "Refresh QMT read-only holdings first, then rerun this command."
        exit 3
    }

    Invoke-Step "Regenerate official AI-reviewed holding plan" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_holding_plan_snapshot.ps1 -Date $resolvedDate -Direct -AI -RequireAI
    }

    $officialPlan = Join-Path $ProjectRoot ("reports\holding_plan\{0}.json" -f $resolvedDate)
    if (-not (Test-Path -LiteralPath $officialPlan -PathType Leaf)) {
        throw "Official holding plan was not created: $officialPlan"
    }

    Invoke-Step "Regenerate official AI-reviewed premarket brief" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_premarket_brief.ps1 --date $resolvedDate --holding-plan $officialPlan --require-holding-plan --write-markdown --ai --require-ai
    }

    if (-not $SkipPostmarketDraft) {
        Invoke-Step "Refresh postmarket draft from the official premarket plan" {
            powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_postmarket_review.ps1 -Date $resolvedDate -Plan $officialPlan
        }
    }

    Invoke-Step "Refresh preopen control report" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_preopen_control_report.ps1 -Date $resolvedDate -OutputDir $OutputDir
    }
}
finally {
    Pop-Location
}
