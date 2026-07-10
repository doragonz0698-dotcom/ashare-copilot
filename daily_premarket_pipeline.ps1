param(
    [string]$Sector = "",
    [int]$Limit = 0,
    [int]$Days = 120,
    [int]$BatchSize = 200,
    [int]$Top = 30,
    [int]$CandidateMinBars = 30,
    [switch]$SkipDownloadHistory,
    [switch]$NoResume,
    [switch]$ResetProgress,
    [string]$ExternalNotes = "",
    [switch]$CollectExternalNews,
    [string]$NewsOutput = "",
    [switch]$NewsOfflineSample,
    [switch]$NewsDryRun,
    [int]$NewsTimeout = 8,
    [int]$NewsMaxAgeDays = 14,
    [switch]$NoQmtQuotes,
    [switch]$NoMarkdown,
    [string]$TradingCalendar = "",
    [string]$TradingDate = "",
    [switch]$SkipTradingDayCheck,
    [switch]$ForceRunOnNonTradingDay,
    [string]$DashboardUrl = "http://127.0.0.1:8765",
    [switch]$DirectHoldingPlanSnapshot,
    [string]$HoldingPlanOutputDir = "",
    [switch]$SkipHoldingPlanSnapshot,
    [switch]$RequireHoldingPlanSnapshot,
    [switch]$CollectActivity,
    [switch]$ConfirmReadAccount,
    [switch]$ArchiveActivity,
    [switch]$AutoUserdata,
    [string]$ActivityOutput = ".\trading_activity_snapshot.yaml",
    [string]$ActivityArchiveDir = ".\reports\activity",
    [int]$ActivityQueryTimeout = 20,
    [string]$ActivityStatusFile = ".\trading_activity_refresh_status.yaml",
    [switch]$SkipActivityReadinessGate,
    [string]$ActivityReadinessOutput = ".\reports\activity_failure\activity-readiness-latest.yaml",
    [string]$ActivityReadinessMarkdown = ".\reports\activity_failure\activity-readiness-latest.md",
    [switch]$Official,
    [switch]$AIPremarketBrief,
    [switch]$RequireAIPremarketBrief,
    [switch]$AIHoldingPlan,
    [switch]$RequireAIHoldingPlan,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ResearchScript = Join-Path $ProjectRoot "run_research_sync.ps1"
$CandidateScript = Join-Path $ProjectRoot "run_candidate_refresh.ps1"
$NewsScript = Join-Path $ProjectRoot "run_premarket_news.ps1"
$BriefScript = Join-Path $ProjectRoot "run_premarket_brief.ps1"
$HoldingPlanScript = Join-Path $ProjectRoot "run_holding_plan_snapshot.ps1"
$ActivityScript = Join-Path $ProjectRoot "run_activity_probe.ps1"
$ActivityReadinessScript = Join-Path $ProjectRoot "run_activity_readiness.ps1"
$CalendarScript = Join-Path $ProjectRoot "trading_calendar.py"
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$Deps = Join-Path $ProjectRoot ".deps\qmt36"
$LogDir = Join-Path $ProjectRoot "logs\premarket"
$ExternalNotesLatest = Join-Path $ProjectRoot "reports\external_notes\external-notes-latest.yaml"

function Get-ChinaNow {
    $utcNow = [DateTimeOffset]::UtcNow
    try {
        return [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId($utcNow, "China Standard Time")
    }
    catch {
        return $utcNow.ToOffset([TimeSpan]::FromHours(8))
    }
}

function Get-ChinaNowText {
    return (Get-ChinaNow).ToString("yyyy-MM-dd HH:mm:ss zzz")
}

function Format-Argument {
    param([string]$Value)
    if ($Value -match '[\s"]') {
        return '"' + $Value.Replace('"', '\"') + '"'
    }
    return $Value
}

function Format-Invocation {
    param(
        [string]$ScriptPath,
        [string[]]$ScriptArgs
    )
    if ([System.IO.Path]::GetFileName($ScriptPath) -ieq "powershell.exe") {
        $parts = @((Format-Argument $ScriptPath))
    }
    else {
        $parts = @(
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            (Format-Argument $ScriptPath)
        )
    }
    foreach ($item in $ScriptArgs) {
        $parts += (Format-Argument $item)
    }
    return ($parts -join " ")
}

function Invoke-Step {
    param(
        [string]$Label,
        [string]$ScriptPath,
        [string[]]$ScriptArgs,
        [bool]$AllowFailure = $false
    )

    Write-Host ""
    Write-Host ("[{0}] {1}" -f (Get-ChinaNowText), $Label)
    Write-Host (Format-Invocation $ScriptPath $ScriptArgs)

    if ($DryRun) {
        return $true
    }

    if ([System.IO.Path]::GetFileName($ScriptPath) -ieq "powershell.exe") {
        & $ScriptPath @ScriptArgs
    }
    else {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ScriptPath @ScriptArgs
    }
    if ($LASTEXITCODE -ne 0) {
        if ($AllowFailure) {
            Write-Host ("WARNING: {0} failed with exit code {1}; continuing." -f $Label, $LASTEXITCODE)
            return $false
        }
        throw ("{0} failed with exit code {1}" -f $Label, $LASTEXITCODE)
    }
    return $true
}

function Invoke-TradingDayCheck {
    if ($SkipTradingDayCheck) {
        Write-Host "Trading-day check skipped by parameter."
        return $true
    }

    if (-not (Test-Path -LiteralPath $CalendarScript -PathType Leaf)) {
        throw "Missing script: $CalendarScript"
    }
    if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
        throw "QMT Python not found: $QmtPython"
    }

    $calendarPath = $TradingCalendar.Trim()
    if (-not $calendarPath) {
        $calendarPath = Join-Path $ProjectRoot "trading_calendar.yaml"
    }

    $env:PYTHONIOENCODING = "utf-8"
    if (Test-Path -LiteralPath $Deps -PathType Container) {
        $env:PYTHONPATH = "$Deps;$env:PYTHONPATH"
    }
    Write-Host ""
    Write-Host ("[{0}] Check A-share trading calendar" -f (Get-ChinaNowText))
    Write-Host ("Trading date: {0}" -f $TargetTradingDate)
    Write-Host ("Calendar: {0}" -f $calendarPath)

    $calendarOutput = & $QmtPython $CalendarScript --date $TargetTradingDate --calendar $calendarPath 2>&1
    $checkExit = $LASTEXITCODE
    foreach ($line in $calendarOutput) {
        Write-Host $line
    }
    if ($checkExit -eq 0) {
        return $true
    }
    if ($checkExit -eq 2) {
        if ($ForceRunOnNonTradingDay) {
            Write-Host "Non-trading day detected, but ForceRunOnNonTradingDay is set; continuing."
            return $true
        }
        Write-Host "Non-trading day detected; premarket pipeline will skip today's run."
        return $false
    }
    throw ("Trading-day check failed with exit code {0}" -f $checkExit)
}

if (-not (Test-Path -LiteralPath $ResearchScript -PathType Leaf)) {
    throw "Missing script: $ResearchScript"
}
if (-not (Test-Path -LiteralPath $CandidateScript -PathType Leaf)) {
    throw "Missing script: $CandidateScript"
}
if (-not (Test-Path -LiteralPath $BriefScript -PathType Leaf)) {
    throw "Missing script: $BriefScript"
}
if ($CollectExternalNews -and -not (Test-Path -LiteralPath $NewsScript -PathType Leaf)) {
    throw "Missing script: $NewsScript"
}
if (-not $SkipHoldingPlanSnapshot -and -not (Test-Path -LiteralPath $HoldingPlanScript -PathType Leaf)) {
    throw "Missing script: $HoldingPlanScript"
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

Set-Location -LiteralPath $ProjectRoot

$TargetTradingDate = $TradingDate.Trim()
if (-not $TargetTradingDate) {
    $TargetTradingDate = (Get-ChinaNow).ToString("yyyy-MM-dd")
}

if ($Official) {
    $RequireHoldingPlanSnapshot = $true
    $AIPremarketBrief = $true
    $RequireAIPremarketBrief = $true
    $AIHoldingPlan = $true
    $RequireAIHoldingPlan = $true
}

$startedAt = Get-ChinaNow
$runId = $startedAt.ToString("yyyyMMdd-HHmmss")
$logPath = Join-Path $LogDir ("premarket-{0}.log" -f $runId)
$transcriptStarted = $false

if (-not $DryRun) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    Start-Transcript -Path $logPath -Append | Out-Null
    $transcriptStarted = $true
}

try {
    Write-Host ("AShare Copilot daily premarket pipeline started at {0} Beijing time." -f (Get-ChinaNowText))
    if ($Official) {
        Write-Host "Mode: OFFICIAL. AI review is required for both the premarket brief and frozen holding plan."
    }
    else {
        Write-Host "Mode: DRAFT. Local artifacts may be generated without becoming official AI-reviewed references."
        Write-Host "Use -Official for the formal workflow: require frozen holding plan + AI-reviewed brief + AI-reviewed holding plan."
    }
    if ($CollectActivity) {
        if ($SkipActivityReadinessGate) {
            Write-Host ("Read-only activity evidence: enabled. Runtime readiness gate skipped by parameter; QMT order/trade activity will be queried only as local evidence before the holding plan is frozen. Timeout: {0}s." -f $ActivityQueryTimeout)
        }
        else {
            Write-Host ("Read-only activity evidence: enabled. A local runtime readiness gate will run before the {0}s read-only QMT order/trade activity probe." -f $ActivityQueryTimeout)
        }
    }
    else {
        Write-Host "Read-only activity evidence: not refreshed by this run. Existing/missing activity evidence remains visible as a holding-plan gap."
    }
    if ($DryRun) {
        Write-Host "Dry run only; no QMT data will be read and no files will be changed."
    }
    else {
        Write-Host ("Log: {0}" -f $logPath)
    }

    $shouldRunToday = Invoke-TradingDayCheck
    if (-not $shouldRunToday) {
        Write-Host ""
        Write-Host ("AShare Copilot daily premarket pipeline skipped at {0} Beijing time." -f (Get-ChinaNowText))
        return
    }

    $researchArgs = @(
        "--limit", [string]$Limit,
        "--days", [string]$Days,
        "--batch-size", [string]$BatchSize,
        "--top", [string]$Top
    )
    if ($Sector.Trim()) {
        $researchArgs += @("--sector", $Sector.Trim())
    }
    if (-not $NoResume) {
        $researchArgs += "--resume"
    }
    if ($ResetProgress) {
        $researchArgs += "--reset-progress"
    }
    if (-not $SkipDownloadHistory) {
        $researchArgs += "--download-history"
    }

    $null = Invoke-Step "Sync local research data" $ResearchScript $researchArgs

    $candidateArgs = @(
        "--days", [string]$Days,
        "--top", [string]$Top,
        "--min-bars", [string]$CandidateMinBars
    )

    $null = Invoke-Step "Refresh candidates from synced research data" $CandidateScript $candidateArgs

    if ($CollectActivity) {
        $activityProbeAllowed = $true
        if (-not $SkipActivityReadinessGate) {
            Write-Host ""
            Write-Host ("[{0}] Check read-only QMT activity readiness" -f (Get-ChinaNowText))
            Write-Host (Format-Invocation "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $ActivityReadinessScript, "--output", $ActivityReadinessOutput, "--markdown", $ActivityReadinessMarkdown))
            if (-not $DryRun) {
                & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ActivityReadinessScript --output $ActivityReadinessOutput --markdown $ActivityReadinessMarkdown
                if ($LASTEXITCODE -ne 0) {
                    $activityProbeAllowed = $false
                }
            }
            if (-not $activityProbeAllowed) {
                Write-Host "WARNING: activity readiness gate is not ready; skipping the long read-only order/trade probe for this run."
                Write-Host "Existing or missing activity evidence will remain visible as a holding-plan gap."
            }
        }
        if ($activityProbeAllowed) {
            $activityArgs = @(
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                $ActivityScript,
                "-ConfirmReadAccount",
                "-Export",
                "-Output", $ActivityOutput,
                "-QueryTimeout", [string]$ActivityQueryTimeout,
                "-StatusFile", $ActivityStatusFile
            )
            if ($ArchiveActivity) {
                $activityArgs += @("-Archive", "-ArchiveDir", $ActivityArchiveDir)
            }
            if ($AutoUserdata) {
                $activityArgs += "-AutoUserdata"
            }
            $null = Invoke-Step "Refresh read-only QMT order/trade activity evidence" "powershell.exe" $activityArgs
        }
    }

    $briefExternalNotes = $ExternalNotes.Trim()
    if ($CollectExternalNews) {
        if (-not $NewsOutput.Trim()) {
            $NewsOutput = Join-Path $ProjectRoot ("reports\external_notes\external-notes-{0}.yaml" -f $runId)
        }
        $newsArgs = @(
            "--output", $NewsOutput,
            "--candidates", [string]$Top,
            "--timeout", [string]$NewsTimeout,
            "--max-age-days", [string]$NewsMaxAgeDays
        )
        if ($NewsOfflineSample) {
            $newsArgs += "--offline-sample"
        }
        if ($NewsDryRun) {
            $newsArgs += "--dry-run"
        }

        $null = Invoke-Step "Collect external market and company news" $NewsScript $newsArgs
        if (-not $NewsDryRun) {
            $briefExternalNotes = $NewsOutput
            if (Test-Path -LiteralPath $NewsOutput -PathType Leaf) {
                $latestDir = Split-Path -Parent $ExternalNotesLatest
                if (-not (Test-Path -LiteralPath $latestDir -PathType Container)) {
                    New-Item -ItemType Directory -Path $latestDir | Out-Null
                }
                Copy-Item -LiteralPath $NewsOutput -Destination $ExternalNotesLatest -Force
                Write-Host ("Updated latest external notes: {0}" -f $ExternalNotesLatest)
            }
        }
    }

    $baseBriefArgs = @("--candidates", [string]$Top)
    $baseBriefArgs += @("--date", $TargetTradingDate)
    if (-not $NoMarkdown) {
        $baseBriefArgs += "--write-markdown"
    }
    if ($briefExternalNotes.Trim()) {
        $baseBriefArgs += @("--external-notes", $briefExternalNotes.Trim())
    }
    if ($NoQmtQuotes) {
        $baseBriefArgs += "--no-qmt-quotes"
    }

    if (-not $SkipHoldingPlanSnapshot) {
        $null = Invoke-Step "Generate local premarket brief draft" $BriefScript $baseBriefArgs

        $snapshotArgs = @(
            "-DashboardUrl", $DashboardUrl,
            "-Date", $TargetTradingDate
        )
        if ($DirectHoldingPlanSnapshot) {
            $snapshotArgs += "-Direct"
        }
        $holdingPlanDirForBrief = Join-Path $ProjectRoot "reports\holding_plan"
        if ($HoldingPlanOutputDir.Trim()) {
            $holdingPlanDirForBrief = $HoldingPlanOutputDir.Trim()
            $snapshotArgs += @("-OutputDir", $holdingPlanDirForBrief)
        }
        if ($AIHoldingPlan -or $RequireAIHoldingPlan) {
            $snapshotArgs += "-AI"
        }
        if ($RequireAIHoldingPlan) {
            $snapshotArgs += "-RequireAI"
        }
        $allowSnapshotFailure = -not ([bool]$RequireHoldingPlanSnapshot -or [bool]$RequireAIHoldingPlan)
        $snapshotOk = Invoke-Step -Label "Freeze premarket holding plan snapshot" -ScriptPath $HoldingPlanScript -ScriptArgs $snapshotArgs -AllowFailure $allowSnapshotFailure
        if (-not $snapshotOk) {
            Write-Host "Holding-plan snapshot requires the local dashboard /api/daily-plan endpoint."
            Write-Host "Start the dashboard first, or rerun with -DirectHoldingPlanSnapshot to build from local files without the HTTP dashboard."
        }

        $holdingPlanPathForBrief = Join-Path $holdingPlanDirForBrief ("{0}.json" -f $TargetTradingDate)
        $finalBriefArgs = @($baseBriefArgs)
        $finalBriefArgs += @("--holding-plan", $holdingPlanPathForBrief, "--require-holding-plan")
        if ($AIPremarketBrief -or $RequireAIPremarketBrief) {
            $finalBriefArgs += "--ai"
        }
        if ($RequireAIPremarketBrief) {
            $finalBriefArgs += "--require-ai"
        }
        $allowFinalBriefFailure = -not ([bool]$RequireAIPremarketBrief)
        $null = Invoke-Step -Label "Generate final premarket brief with frozen holding plan" -ScriptPath $BriefScript -ScriptArgs $finalBriefArgs -AllowFailure $allowFinalBriefFailure
    }
    else {
        $briefArgs = @($baseBriefArgs)
        if ($AIPremarketBrief -or $RequireAIPremarketBrief) {
            $briefArgs += "--ai"
        }
        if ($RequireAIPremarketBrief) {
            $briefArgs += "--require-ai"
        }
        $null = Invoke-Step "Generate local premarket brief" $BriefScript $briefArgs
    }

    Write-Host ""
    Write-Host ("AShare Copilot daily premarket pipeline finished at {0} Beijing time." -f (Get-ChinaNowText))
}
finally {
    if ($transcriptStarted) {
        Stop-Transcript | Out-Null
    }
}
