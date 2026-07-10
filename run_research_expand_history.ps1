param(
    [string]$Sector = "$([char]0x6CAA)$([char]0x6DF1)A$([char]0x80A1)",
    [string]$TargetStart = "20100101",
    [int]$Days = 5000,
    [int]$BatchSize = 200,
    [switch]$NoDownloadHistory,
    [switch]$ResetProgress,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ResearchScript = Join-Path $ProjectRoot "run_research_sync.ps1"

if (-not (Test-Path -LiteralPath $ResearchScript -PathType Leaf)) {
    throw "Missing script: $ResearchScript"
}

$argsList = @(
    "--sector", $Sector,
    "--limit", "0",
    "--start", $TargetStart,
    "--days", [string]$Days,
    "--batch-size", [string]$BatchSize,
    "--resume",
    "--skip-scan",
    "--top", "0"
)

if (-not $NoDownloadHistory) {
    $argsList += "--download-history"
}
if ($ResetProgress) {
    $argsList += "--reset-progress"
}

if ($DryRun) {
    Write-Host "[DRY RUN] Historical expansion command preview only. No QMT data will be read and no local database will be written."
    $previewArgsList = @()
    foreach ($arg in $argsList) {
        if ($arg -eq $Sector) {
            $previewArgsList += "<script-default-Ashare-sector>"
        } else {
            $previewArgsList += $arg
        }
    }
    Write-Host ("& `"{0}`" {1}" -f $ResearchScript, ($previewArgsList -join " "))
    exit 0
}

& $ResearchScript @argsList
exit $LASTEXITCODE
