param(
    [switch]$Mock,
    [switch]$NoBrowser,
    [int]$Port = 8765,
    [switch]$LiveHoldings,
    [switch]$NoLiveHoldings,
    [int]$HoldingsRefreshInterval = 30,
    [switch]$LiveActivity,
    [int]$ActivityRefreshInterval = 120,
    [string]$Browser = "msedge.exe",
    [switch]$ForceRestart
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QmtPython = "D:\DFZQxtqmt_client_real_win64\bin.x64\python.exe"
$QmtPythonw = "D:\DFZQxtqmt_client_real_win64\bin.x64\pythonw.exe"
$DashboardPython = $QmtPython
if (Test-Path -LiteralPath $QmtPythonw -PathType Leaf) {
    $DashboardPython = $QmtPythonw
}
$Deps = Join-Path $ProjectRoot ".deps\qmt36"
$Url = "http://127.0.0.1:$Port/"
$ApiUrl = "http://127.0.0.1:$Port/api/health"
$LogDir = Join-Path $ProjectRoot "logs"
$OutLog = Join-Path $LogDir "dashboard.out.log"
$ErrLog = Join-Path $LogDir "dashboard.err.log"
$LauncherCmd = Join-Path $LogDir "dashboard_launcher.cmd"

function Test-DashboardReady {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $ApiUrl -TimeoutSec 3
        if ($response.StatusCode -eq 200) {
            return $response.Content | ConvertFrom-Json
        }
    }
    catch {
        return $null
    }
    return $null
}

function Wait-DashboardReady {
    param([int]$TimeoutSeconds = 45)

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $state = Test-DashboardReady
        if ($state) {
            return $state
        }
        Start-Sleep -Milliseconds 800
    }
    return $null
}

function Get-DashboardPidForPort {
    param([int]$TargetPort)

    try {
        $connection = Get-NetTCPConnection -LocalPort $TargetPort -State Listen -ErrorAction Stop |
            Select-Object -First 1
        if ($connection -and $connection.OwningProcess) {
            return [int]$connection.OwningProcess
        }
    }
    catch {
        # Some Windows environments do not expose Get-NetTCPConnection reliably.
    }

    try {
        $lines = netstat -ano
        foreach ($line in $lines) {
            if ($line -match "^\s*TCP\s+\S+:$TargetPort\s+\S+\s+LISTENING\s+(\d+)\s*$") {
                return [int]$Matches[1]
            }
        }
    }
    catch {
        return $null
    }

    return $null
}

function Stop-DashboardOnPort {
    param([int]$TargetPort)

    $portProcessId = Get-DashboardPidForPort -TargetPort $TargetPort
    if (-not $portProcessId) {
        return
    }

    $process = Get-Process -Id $portProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        return
    }

    $commandLine = ""
    try {
        $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $portProcessId" -ErrorAction Stop
        if ($processInfo) {
            $commandLine = [string]$processInfo.CommandLine
        }
    }
    catch {
        $commandLine = ""
    }

    $looksLikeDashboard = $false
    if ($commandLine -match "dashboard\.py") {
        $looksLikeDashboard = $true
    }
    elseif (($process.ProcessName -in @("python", "pythonw")) -and ($process.Path -in @($QmtPython, $QmtPythonw, $DashboardPython))) {
        $looksLikeDashboard = $true
    }

    if (-not $looksLikeDashboard) {
        throw "Port $TargetPort is owned by PID $portProcessId ($($process.ProcessName)), but it does not look like AShare Copilot dashboard.py. Refusing to stop it."
    }

    Stop-Process -Id $portProcessId -Force
    Start-Sleep -Seconds 2
}

function ConvertTo-CmdQuoted {
    param([string]$Value)
    return '"' + ($Value -replace '"', '""') + '"'
}

function Start-DashboardViaCmdLauncher {
    param([string[]]$Arguments)

    $quotedArgs = @()
    foreach ($arg in $Arguments) {
        $quotedArgs += ConvertTo-CmdQuoted $arg
    }

    $cmdLines = @(
        "@echo off",
        "cd /d $(ConvertTo-CmdQuoted $ProjectRoot)",
        "if exist $(ConvertTo-CmdQuoted $Deps) set ""PYTHONPATH=$Deps;%PYTHONPATH%""",
        "$(ConvertTo-CmdQuoted $DashboardPython) $($quotedArgs -join ' ') >> $(ConvertTo-CmdQuoted $OutLog) 2>> $(ConvertTo-CmdQuoted $ErrLog)"
    )
    Set-Content -LiteralPath $LauncherCmd -Value $cmdLines -Encoding ASCII

    try {
        $startup = ([wmiclass]"Win32_ProcessStartup").CreateInstance()
        $startup.ShowWindow = 0
        $processClass = [wmiclass]"Win32_Process"
        $commandLine = "cmd.exe /d /c call $(ConvertTo-CmdQuoted $LauncherCmd)"
        $result = $processClass.Create($commandLine, $ProjectRoot, $startup)
        if ($result.ReturnValue -ne 0) {
            throw "WMI launcher failed with code $($result.ReturnValue)"
        }
    }
    catch {
        Write-Host "Hidden launcher was unavailable; using the cmd fallback launcher." -ForegroundColor Yellow
        $cmdExe = $env:ComSpec
        if (-not $cmdExe) {
            $cmdExe = "cmd.exe"
        }
        $argumentLine = "/d /c call $(ConvertTo-CmdQuoted $LauncherCmd)"
        Start-Process `
            -FilePath $cmdExe `
            -ArgumentList $argumentLine `
            -WorkingDirectory $ProjectRoot `
            -WindowStyle Hidden | Out-Null
    }
}

function Start-DashboardBackground {
    param([string[]]$Arguments)

    try {
        $process = Start-Process `
            -FilePath $DashboardPython `
            -ArgumentList $Arguments `
            -WorkingDirectory $ProjectRoot `
            -WindowStyle Hidden `
            -PassThru
        Add-Content -LiteralPath $OutLog -Value ("[{0}] Started hidden dashboard process PID {1}: {2}" -f (Get-Date).ToString("s"), $process.Id, ($Arguments -join " "))
        Start-Sleep -Milliseconds 800
        if ($process.HasExited) {
            throw "Dashboard process exited immediately with code $($process.ExitCode)"
        }
    }
    catch {
        Write-Host "Standard dashboard launcher was unavailable; using the local fallback launcher." -ForegroundColor Yellow
        Start-DashboardViaCmdLauncher -Arguments $Arguments
    }
}

function Open-DashboardUrl {
    param([string]$TargetUrl)

    try {
        Start-Process -FilePath $Browser -ArgumentList $TargetUrl | Out-Null
    }
    catch {
        Write-Host "Could not open with $Browser; using Windows default browser." -ForegroundColor Yellow
        Start-Process $TargetUrl
    }
}

if (-not (Test-Path -LiteralPath $QmtPython -PathType Leaf)) {
    throw "QMT Python not found: $QmtPython"
}

if (Test-Path -LiteralPath $Deps -PathType Container) {
    $env:PYTHONPATH = "$Deps;$env:PYTHONPATH"
}

if ($ForceRestart) {
    Stop-DashboardOnPort -TargetPort $Port
}

$state = Test-DashboardReady
if (-not $state) {
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

    $argsList = @("-u", "dashboard.py", "--port", "$Port")
    $enableLiveHoldings = (-not $Mock) -and (-not $NoLiveHoldings)
    if ($LiveActivity -and -not $Mock) {
        $enableLiveHoldings = $true
    }
    if ($LiveHoldings -and -not $Mock) {
        $enableLiveHoldings = $true
    }
    if ($Mock) {
        $argsList += "--mock"
    }
    if ($enableLiveHoldings) {
        $argsList += "--live-holdings"
        $argsList += "--holdings-refresh-interval"
        $argsList += "$HoldingsRefreshInterval"
    }
    if ($LiveActivity -and -not $Mock) {
        $argsList += "--live-activity"
        $argsList += "--activity-refresh-interval"
        $argsList += "$ActivityRefreshInterval"
    }

    Start-DashboardBackground -Arguments $argsList

    $state = Wait-DashboardReady
}

if (-not $state) {
    Write-Host "AShare Copilot dashboard did not become ready." -ForegroundColor Red
    Write-Host "Check logs:" -ForegroundColor Yellow
    Write-Host "  $OutLog"
    Write-Host "  $ErrLog"
    exit 1
}

Write-Host "AShare Copilot dashboard is ready:" -ForegroundColor Green
Write-Host "  $Url"
Write-Host "Mode: $($state.mode), Status: $($state.status), Ticks: $($state.tick_count)"

foreach ($stock in $state.stocks) {
    if ($stock.quote) {
        Write-Host ("{0} {1} price={2} source={3}" -f $stock.code, $stock.name, $stock.quote.latest_price, $stock.quote.source)
    }
}

if (-not $NoBrowser) {
    Open-DashboardUrl -TargetUrl $Url
}
