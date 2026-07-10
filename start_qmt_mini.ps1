$ErrorActionPreference = "Stop"

$QmtBin = "D:\DFZQxtqmt_client_real_win64\bin.x64"
$MiniQmt = Join-Path $QmtBin "XtMiniQmt.exe"

if (-not (Test-Path -LiteralPath $MiniQmt -PathType Leaf)) {
    throw "XtMiniQmt.exe not found: $MiniQmt"
}

Start-Process -FilePath $MiniQmt -WorkingDirectory $QmtBin
