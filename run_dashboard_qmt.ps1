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

$dashboardArgs = @($args)
$hasMock = $dashboardArgs -contains "--mock"
$hasLiveHoldings = $dashboardArgs -contains "--live-holdings"
$hasNoLiveHoldings = $dashboardArgs -contains "--no-live-holdings"

if ($hasNoLiveHoldings) {
    $dashboardArgs = @($dashboardArgs | Where-Object { $_ -ne "--no-live-holdings" })
}
elseif (-not $hasMock -and -not $hasLiveHoldings) {
    $dashboardArgs += "--live-holdings"
}

& $QmtPython (Join-Path $ProjectRoot "dashboard.py") @dashboardArgs
