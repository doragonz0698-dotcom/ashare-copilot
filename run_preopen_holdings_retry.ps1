param(
    [string]$Date = "",
    [switch]$ConfirmReadAccount,
    [int]$MaxAttempts = 6,
    [int]$IntervalSeconds = 60,
    [int]$AccountIndex = 1,
    [string]$Userdata = "D:\DFZQxtqmt_client_real_win64\userdata_mini",
    [string]$HoldingsSnapshot = ".\holdings_snapshot.yaml"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RefreshScript = Join-Path $ProjectRoot "run_preopen_official_refresh.ps1"
$ControlReportScript = Join-Path $ProjectRoot "run_preopen_control_report.ps1"
$RetryStatusPath = Join-Path $ProjectRoot "reports\preopen\holdings-retry-latest.json"

if (-not $ConfirmReadAccount) {
    throw "Preopen holdings retry requires -ConfirmReadAccount because it repeatedly reads local QMT account/position data in read-only mode."
}

if ($MaxAttempts -lt 1) {
    throw "MaxAttempts must be at least 1."
}

if ($IntervalSeconds -lt 0) {
    throw "IntervalSeconds cannot be negative."
}

if (-not (Test-Path -LiteralPath $RefreshScript -PathType Leaf)) {
    throw "Missing script: $RefreshScript"
}

function Get-ChinaNowText {
    return [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId((Get-Date), "China Standard Time").ToString("yyyy-MM-dd HH:mm:ss")
}

function Write-RetryStatus {
    param(
        [string]$Status,
        [string]$Message,
        [array]$Attempts,
        [string]$HoldingsCashStatus = "",
        [int]$ExitCode = 0
    )
    $statusDir = Split-Path -Parent $RetryStatusPath
    if (-not (Test-Path -LiteralPath $statusDir -PathType Container)) {
        New-Item -ItemType Directory -Path $statusDir | Out-Null
    }
    $payload = [ordered]@{
        generated_at = Get-ChinaNowText
        time_zone_label = "China Mainland time / Beijing time"
        status = $Status
        message = $Message
        exit_code = $ExitCode
        date = $Date
        max_attempts = $MaxAttempts
        interval_seconds = $IntervalSeconds
        attempts_count = $Attempts.Count
        holdings_cash_status = $HoldingsCashStatus
        attempts = $Attempts
        read_only = $true
        confirm_read_account = $true
        queries_holdings_asset_positions = $true
        queries_orders_or_trades = $false
        calls_ai = $false
        broker_action = $false
        official_refresh_performed = $false
        next_when_ready = ".\run_preopen_official_refresh.ps1 -Date <trading-date> -ConfirmOfficialRefresh"
    }
    $payload | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $RetryStatusPath -Encoding UTF8
}

function Read-ControlReport {
    param([string]$TradingDate)
    $path = if ($TradingDate) {
        Join-Path $ProjectRoot ("reports\preopen\{0}-control.json" -f $TradingDate)
    } else {
        Join-Path $ProjectRoot "reports\preopen\preopen-control-latest.json"
    }
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        return $null
    }
    try {
        return Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    }
    catch {
        return $null
    }
}

function Refresh-PreopenControlReport {
    if (-not (Test-Path -LiteralPath $ControlReportScript -PathType Leaf)) {
        Write-Host "Preopen control report script is missing; retry status was written but dashboard summary may stay stale."
        return
    }

    $args = @(
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", $ControlReportScript
    )
    if ($Date) {
        $args += @("-Date", $Date)
    }

    & powershell.exe @args
    if ($LASTEXITCODE -ne 0) {
        Write-Host ("Preopen control report refresh after retry status failed with exit_code={0}." -f $LASTEXITCODE)
    }
}

$attempts = @()
Write-RetryStatus -Status "running" -Message "Preopen read-only holdings retry started." -Attempts $attempts

Push-Location $ProjectRoot
try {
    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        $startedAt = Get-ChinaNowText
        $args = @(
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-File", $RefreshScript,
            "-RefreshHoldings",
            "-ConfirmReadAccount",
            "-AccountIndex", $AccountIndex,
            "-Userdata", $Userdata,
            "-HoldingsSnapshot", $HoldingsSnapshot
        )
        if ($Date) {
            $args += @("-Date", $Date)
        }

        Write-Host ""
        Write-Host ("== Read-only holdings retry attempt {0}/{1} ==" -f $attempt, $MaxAttempts)
        & powershell.exe @args
        $exitCode = if ($LASTEXITCODE -ne $null) { [int]$LASTEXITCODE } else { 0 }

        $control = Read-ControlReport -TradingDate $Date
        $resolvedDate = ""
        $holdingsCashStatus = ""
        $officialStatus = ""
        if ($control -ne $null) {
            $resolvedDate = [string]$control.trading_date
            if ($control.readiness -ne $null) {
                $holdingsCashStatus = [string]$control.readiness.holdings_cash_status
                $officialStatus = [string]$control.readiness.official_account_plan_status
            }
        }

        $attempts += [ordered]@{
            attempt = $attempt
            started_at = $startedAt
            finished_at = Get-ChinaNowText
            exit_code = $exitCode
            trading_date = $resolvedDate
            holdings_cash_status = $holdingsCashStatus
            official_account_plan_status = $officialStatus
        }

        if ($exitCode -eq 0 -and $holdingsCashStatus -eq "ready") {
            Write-RetryStatus -Status "success" -Message "Read-only holdings quality is ready. Official refresh was not run by this retry script." -Attempts $attempts -HoldingsCashStatus $holdingsCashStatus -ExitCode 0
            Refresh-PreopenControlReport
            Write-Host ""
            Write-Host "Read-only holdings quality is ready. Official AI refresh was not run."
            Write-Host "Next: .\run_preopen_official_refresh.ps1 -Date $resolvedDate -ConfirmOfficialRefresh"
            exit 0
        }

        $displayHoldingsStatus = if ($holdingsCashStatus) { $holdingsCashStatus } else { "--" }
        $message = "Attempt {0}/{1} finished with exit_code={2}, holdings_cash_status={3}." -f $attempt, $MaxAttempts, $exitCode, $displayHoldingsStatus
        Write-RetryStatus -Status "running" -Message $message -Attempts $attempts -HoldingsCashStatus $holdingsCashStatus -ExitCode $exitCode

        if ($attempt -lt $MaxAttempts -and $IntervalSeconds -gt 0) {
            Start-Sleep -Seconds $IntervalSeconds
        }
    }

    $last = if ($attempts.Count) { $attempts[$attempts.Count - 1] } else { $null }
    $lastStatus = if ($last -ne $null) { [string]$last.holdings_cash_status } else { "" }
    $lastExit = if ($last -ne $null) { [int]$last.exit_code } else { 1 }
    Write-RetryStatus -Status "exhausted" -Message "Read-only holdings retry exhausted without ready holdings quality." -Attempts $attempts -HoldingsCashStatus $lastStatus -ExitCode $lastExit
    Refresh-PreopenControlReport
    exit $lastExit
}
finally {
    Pop-Location
}
