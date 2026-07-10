param(
    [string]$Date = "",
    [string]$OutputDir = ".\reports\preopen",
    [switch]$SkipPostmarketDraft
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

Push-Location $ProjectRoot
try {
    $dateArgs = @()
    if ($Date) {
        $dateArgs += @("-Date", $Date)
    }

    Invoke-Step "Generate AI-reviewed local holding-plan reference draft" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_holding_plan_snapshot.ps1 @dateArgs -Direct -AI -RequireAI -LocalReferenceOnly
    }

    $resolvedDate = $Date
    if (-not $resolvedDate) {
        $resolvedDate = & $QmtPython -c "from time_utils import china_today; print(china_today())"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to resolve China trading date."
        }
        $resolvedDate = ($resolvedDate -join "").Trim()
    }

    $draftPlan = Join-Path $ProjectRoot ("reports\holding_plan\{0}.draft.json" -f $resolvedDate)
    if (-not (Test-Path -LiteralPath $draftPlan -PathType Leaf)) {
        throw "Local reference draft was not created: $draftPlan"
    }

    Invoke-Step "Generate AI-reviewed local premarket brief draft" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_premarket_brief.ps1 --date $resolvedDate --holding-plan $draftPlan --require-holding-plan --write-markdown --ai --require-ai --local-reference-only
    }

    if (-not $SkipPostmarketDraft) {
        Invoke-Step "Refresh postmarket draft from local AI reference" {
            powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_postmarket_review.ps1 -Date $resolvedDate -Plan $draftPlan
        }
    }

    Invoke-Step "Refresh preopen control report" {
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_preopen_control_report.ps1 -Date $resolvedDate -OutputDir $OutputDir
    }

    Write-Host ""
    Write-Host "Local AI reference is ready for manual review only."
    Write-Host "It is not an official current-account plan until holdings/cash/sellable quality is ready and the official refresh path succeeds."
}
finally {
    Pop-Location
}
