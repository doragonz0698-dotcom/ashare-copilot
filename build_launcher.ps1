param(
    [string]$Output = "AShare Copilot.exe"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourcePath = Join-Path $ProjectRoot "launcher\AShareCopilotLauncher.cs"
$OutputPath = Join-Path $ProjectRoot $Output

if (-not (Test-Path -LiteralPath $SourcePath -PathType Leaf)) {
    throw "Missing launcher source: $SourcePath"
}

$source = Get-Content -LiteralPath $SourcePath -Raw -Encoding UTF8
Add-Type `
    -TypeDefinition $source `
    -ReferencedAssemblies @("System.Windows.Forms", "System.Drawing") `
    -OutputAssembly $OutputPath `
    -OutputType WindowsApplication

Write-Host "Built launcher: $OutputPath"
