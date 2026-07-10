$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$Target = Join-Path $ProjectRoot ".deps\qmt36"
$Requirements = Join-Path $ProjectRoot "requirements-qmt36.txt"

if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
    throw "QMT Python not found: $QmtPython"
}

New-Item -ItemType Directory -Force -Path $Target | Out-Null
& $QmtPython -m pip install --upgrade --target $Target -r $Requirements
