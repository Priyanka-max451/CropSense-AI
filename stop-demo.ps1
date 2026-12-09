[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$runtimeDir = Join-Path $env:LOCALAPPDATA 'CropSenseAI\quick-tunnel-demo'
$python = [IO.Path]::GetFullPath((Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) '.venv\Scripts\python.exe'))
$cloudflared = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\cloudflared\cloudflared.exe'))

function Stop-OwnedProcess([string]$PidFile, [string]$ExpectedPath, [string]$RequiredCommandText) {
    if (-not (Test-Path -LiteralPath $PidFile -PathType Leaf)) {
        return
    }
    $processId = 0
    if (-not [int]::TryParse((Get-Content -LiteralPath $PidFile -Raw).Trim(), [ref]$processId)) {
        throw "Invalid process id file: $PidFile. It was left untouched."
    }

    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
    if ($null -eq $process) {
        Remove-Item -LiteralPath $PidFile -Force
        Write-Host "Process $processId was already stopped."
        return
    }

    $actualPath = [IO.Path]::GetFullPath($process.ExecutablePath)
    if ($actualPath -ne $ExpectedPath -or $process.CommandLine -notlike "*$RequiredCommandText*") {
        throw "PID $processId no longer matches the managed demo process. Refusing to stop it; process record left at $PidFile."
    }

    Stop-Process -Id $processId -Force
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) {
            Remove-Item -LiteralPath $PidFile -Force
            Write-Host "Stopped managed process $processId."
            return
        }
        Start-Sleep -Milliseconds 250
    }
    throw "Process $processId did not stop in time. Its process record remains at $PidFile."
}

if (-not (Test-Path -LiteralPath $runtimeDir -PathType Container)) {
    Write-Host 'No CropSense Quick Tunnel demo processes are recorded.'
    return
}

Stop-OwnedProcess (Join-Path $runtimeDir 'cloudflared.pid') $cloudflared 'tunnel --no-autoupdate --url http://127.0.0.1:8000'
Stop-OwnedProcess (Join-Path $runtimeDir 'backend.pid') $python 'uvicorn backend.main:app --host 127.0.0.1 --port 8000'

$urlFile = Join-Path $runtimeDir 'tunnel-url.txt'
if (Test-Path -LiteralPath $urlFile) {
    Remove-Item -LiteralPath $urlFile -Force
}
Write-Host 'The temporary public URL is no longer active. Local SQLite data was not changed.'
