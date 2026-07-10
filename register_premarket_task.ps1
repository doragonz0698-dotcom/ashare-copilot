param(
    [string]$TaskName = "AShareCopilotPremarket",
    [string]$AtChinaTime = "08:30",
    [string]$AtLocalTime = "",
    [string]$Sector = "",
    [int]$Limit = 0,
    [int]$Days = 120,
    [int]$BatchSize = 200,
    [int]$Top = 30,
    [switch]$SkipDownloadHistory,
    [switch]$CollectExternalNews,
    [switch]$CollectActivity,
    [switch]$ConfirmReadAccount,
    [switch]$ArchiveActivity,
    [switch]$AutoUserdata,
    [switch]$NewsOfflineSample,
    [int]$NewsTimeout = 8,
    [switch]$Official,
    [switch]$Draft,
    [switch]$AIPremarketBrief,
    [switch]$RequireAIPremarketBrief,
    [switch]$AIHoldingPlan,
    [switch]$RequireAIHoldingPlan,
    [switch]$NoResume,
    [switch]$NoMarkdown,
    [string]$ExternalNotes = "",
    [switch]$NoQmtQuotes,
    [switch]$Apply
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PipelineScript = Join-Path $ProjectRoot "daily_premarket_pipeline.ps1"

function Parse-TimeText {
    param([string]$TimeText)
    if ($TimeText -notmatch '^([01]?\d|2[0-3]):([0-5]\d)$') {
        throw "Time must use HH:mm format, for example 08:30 or 17:30."
    }
    return @{
        Hour = [int]$Matches[1]
        Minute = [int]$Matches[2]
    }
}

function Convert-ChinaTimeToLocalToday {
    param([string]$ChinaTimeText)
    $parts = Parse-TimeText $ChinaTimeText
    $chinaTz = [TimeZoneInfo]::FindSystemTimeZoneById("China Standard Time")
    $localTz = [TimeZoneInfo]::Local
    $chinaToday = [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $chinaTz).Date
    $chinaRunAt = $chinaToday.AddHours($parts.Hour).AddMinutes($parts.Minute)
    $utcRunAt = [TimeZoneInfo]::ConvertTimeToUtc($chinaRunAt, $chinaTz)
    return [TimeZoneInfo]::ConvertTimeFromUtc($utcRunAt, $localTz)
}

function Get-LocalRunAt {
    if ($AtLocalTime.Trim()) {
        $parts = Parse-TimeText $AtLocalTime.Trim()
        return (Get-Date).Date.AddHours($parts.Hour).AddMinutes($parts.Minute)
    }
    return Convert-ChinaTimeToLocalToday $AtChinaTime
}

function Quote-ScheduledArgument {
    param([string]$Value)
    if ($Value -match '[\s"]') {
        return '"' + $Value.Replace('"', '\"') + '"'
    }
    return $Value
}

function Format-UtcOffset {
    param([TimeSpan]$Offset)
    $sign = "+"
    if ($Offset.Ticks -lt 0) {
        $sign = "-"
        $Offset = $Offset.Negate()
    }
    return ("UTC{0}{1:00}:{2:00}" -f $sign, [int]$Offset.TotalHours, $Offset.Minutes)
}

if (-not (Test-Path -LiteralPath $PipelineScript -PathType Leaf)) {
    throw "Missing pipeline script: $PipelineScript"
}
if ($CollectActivity -and -not $ConfirmReadAccount) {
    throw "CollectActivity requires -ConfirmReadAccount because the scheduled task will read local QMT order/trade activity in read-only mode."
}
if ($Draft -and $Official) {
    throw "Use either -Draft or -Official, not both."
}
if (-not $Draft) {
    $Official = $true
}

$localRunAt = Get-LocalRunAt
$localOffset = [TimeZoneInfo]::Local.GetUtcOffset($localRunAt)
$pipelineArgs = @(
    "-NoProfile",
    "-ExecutionPolicy",
    "Bypass",
    "-File",
    (Quote-ScheduledArgument $PipelineScript),
    "-Limit",
    [string]$Limit,
    "-Days",
    [string]$Days,
    "-BatchSize",
    [string]$BatchSize,
    "-Top",
    [string]$Top
)

if ($Sector.Trim()) {
    $pipelineArgs += @("-Sector", (Quote-ScheduledArgument $Sector.Trim()))
}
if ($SkipDownloadHistory) {
    $pipelineArgs += "-SkipDownloadHistory"
}
if ($CollectExternalNews) {
    $pipelineArgs += @("-CollectExternalNews", "-NewsTimeout", [string]$NewsTimeout)
}
if ($CollectActivity) {
    $pipelineArgs += @("-CollectActivity", "-ConfirmReadAccount")
    if ($ArchiveActivity) {
        $pipelineArgs += "-ArchiveActivity"
    }
    if ($AutoUserdata) {
        $pipelineArgs += "-AutoUserdata"
    }
}
if ($Official) {
    $pipelineArgs += "-Official"
}
if ($AIPremarketBrief) {
    $pipelineArgs += "-AIPremarketBrief"
}
if ($RequireAIPremarketBrief) {
    $pipelineArgs += "-RequireAIPremarketBrief"
}
if ($AIHoldingPlan) {
    $pipelineArgs += "-AIHoldingPlan"
}
if ($RequireAIHoldingPlan) {
    $pipelineArgs += "-RequireAIHoldingPlan"
}
if ($NewsOfflineSample) {
    $pipelineArgs += "-NewsOfflineSample"
}
if ($NoResume) {
    $pipelineArgs += "-NoResume"
}
if ($NoMarkdown) {
    $pipelineArgs += "-NoMarkdown"
}
if ($ExternalNotes.Trim()) {
    $pipelineArgs += @("-ExternalNotes", (Quote-ScheduledArgument $ExternalNotes.Trim()))
}
if ($NoQmtQuotes) {
    $pipelineArgs += "-NoQmtQuotes"
}

$argumentText = $pipelineArgs -join " "

Write-Host "AShare Copilot premarket task preview"
Write-Host ("Task name: {0}" -f $TaskName)
if ($Official) {
    Write-Host "Mode: OFFICIAL. The scheduled pipeline requires AI-reviewed frozen holding plan and AI-reviewed premarket brief."
}
else {
    Write-Host "Mode: DRAFT. Add no -Draft flag for the default official scheduled workflow."
}
if ($AtLocalTime.Trim()) {
    Write-Host ("Requested local time: {0}" -f $AtLocalTime.Trim())
}
else {
    Write-Host ("Requested Beijing time: {0}" -f $AtChinaTime)
}
Write-Host ("Windows local trigger time today: {0} ({1}, {2})" -f $localRunAt.ToString("yyyy-MM-dd HH:mm:ss"), [TimeZoneInfo]::Local.StandardName, (Format-UtcOffset $localOffset))
Write-Host "Task Scheduler stores daily triggers in Windows local time. If the local DST offset changes, rerun this helper."
Write-Host ("Execute: powershell.exe {0}" -f $argumentText)

if (-not $Apply) {
    Write-Host ""
    Write-Host "Preview only. Add -Apply to register or update the Windows Scheduled Task."
    return
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argumentText -WorkingDirectory $ProjectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $localRunAt
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$description = "AShare Copilot read-only daily premarket research sync and brief generation. No trading or account credential actions."

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description $description -Force | Out-Null
Write-Host ("Registered scheduled task: {0}" -f $TaskName)
