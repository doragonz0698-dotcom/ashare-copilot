param(
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"

$envPath = Join-Path $PSScriptRoot ".env"
$examplePath = Join-Path $PSScriptRoot ".env.example"

if (-not (Test-Path -LiteralPath $envPath)) {
    if (Test-Path -LiteralPath $examplePath) {
        Copy-Item -LiteralPath $examplePath -Destination $envPath
    } else {
        @"
# Local-only OpenAI settings for AShare Copilot.
# Never paste the key into chat, screenshots, docs, commits, or QMT configuration.

OPENAI_API_KEY=
ASHARE_COPILOT_AI_ENABLED=0
OPENAI_MODEL=gpt-5.5
OPENAI_SMOKE_MODEL=gpt-5.4-mini
OPENAI_REASONING_EFFORT=low
OPENAI_MAX_OUTPUT_TOKENS=6000
OPENAI_REQUEST_TIMEOUT_SECONDS=180
ASHARE_AI_ENABLED=false
"@ | Set-Content -LiteralPath $envPath -Encoding UTF8
    }
}

Write-Host "Config file: $envPath"
Write-Host "Fill your key after OPENAI_API_KEY=, set ASHARE_COPILOT_AI_ENABLED=1 when you want AI tests, save, then close Notepad."

if (-not $NoOpen) {
    Start-Process notepad.exe -ArgumentList @($envPath)
}
