[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $repoRoot '.venv\Scripts\python.exe'
$cloudflared = Join-Path $env:LOCALAPPDATA 'Programs\cloudflared\cloudflared.exe'
$runtimeDir = Join-Path $env:LOCALAPPDATA 'CropSenseAI\quick-tunnel-demo'
$frontendOrigin = 'https://frontend-lemon-iota-jmxx3bzc15.vercel.app'
$localApi = 'http://127.0.0.1:8000'
$apiProcess = $null
$tunnelProcess = $null
$originalEnvironment = @{}

function Set-DemoEnvironmentValue([string]$Name, [string]$Value) {
    $originalEnvironment[$Name] = [Environment]::GetEnvironmentVariable($Name, 'Process')
    [Environment]::SetEnvironmentVariable($Name, $Value, 'Process')
}

function Restore-DemoEnvironment {
    foreach ($name in $originalEnvironment.Keys) {
        $previous = $originalEnvironment[$name]
        if ($null -eq $previous) {
            [Environment]::SetEnvironmentVariable($name, $null, 'Process')
        } else {
            [Environment]::SetEnvironmentVariable($name, $previous, 'Process')
        }
    }
}

function Test-ApiReady([string]$Url) {
    $response = Invoke-RestMethod -Uri "$Url/health" -Method Get -TimeoutSec 15
    return (
        $response.status -eq 'ok' -and
        $response.crop_model.loaded -eq $true -and
        $response.soil_model.loaded -eq $true -and
        $response.history_store.ok -eq $true
    )
}

function Stop-StartedProcess($Process) {
    if ($null -ne $Process -and -not $Process.HasExited) {
        Stop-Process -Id $Process.Id -Force
    }
}

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The existing virtualenv was not found at $python. Do not reinstall or upgrade ML dependencies for this demo."
}
if (-not (Test-Path -LiteralPath $cloudflared -PathType Leaf)) {
    throw "cloudflared was not found at $cloudflared. Install the official binary first."
}

$os = Get-CimInstance Win32_OperatingSystem
$availableGiB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
if ($availableGiB -lt 2.0) {
    throw "Only $availableGiB GiB RAM is currently available. Close memory-heavy apps and retry when at least 2.0 GiB is available; the loaded backend measured about 1.52 GiB."
}

$dbPathOutput = & $python -c "import os,sys; from dotenv import load_dotenv; load_dotenv(sys.argv[1]); print(os.getenv('CROPSENSE_DB_PATH') or 'data/cropsense.db')" (Join-Path $repoRoot 'backend\.env')
if ($LASTEXITCODE -ne 0) {
    throw 'Could not read the configured SQLite path from the existing Python environment.'
}
$dbPath = $dbPathOutput.Trim()
if (-not [IO.Path]::IsPathRooted($dbPath)) {
    $dbPath = Join-Path $repoRoot $dbPath
}
$dbPath = [IO.Path]::GetFullPath($dbPath)
if (-not (Test-Path -LiteralPath $dbPath -PathType Leaf)) {
    throw "The configured SQLite database does not exist at $dbPath. Refusing to start against a new/empty history database."
}

New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
$apiPidFile = Join-Path $runtimeDir 'backend.pid'
$tunnelPidFile = Join-Path $runtimeDir 'cloudflared.pid'
$urlFile = Join-Path $runtimeDir 'tunnel-url.txt'
if ((Test-Path $apiPidFile) -or (Test-Path $tunnelPidFile)) {
    throw "A previous demo process record exists in $runtimeDir. Run .\stop-demo.ps1 and retry."
}
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 8000 is already in use. Stop the service using it before starting this demo.'
}

$password = $env:CROPSENSE_ADMIN_PASSWORD
if ([string]::IsNullOrEmpty($password) -or $password.Length -lt 16) {
    $securePassword = Read-Host 'Choose/enter the admin password for this temporary demo (16+ characters; input is hidden)' -AsSecureString
    if ($securePassword.Length -lt 16) {
        throw 'The admin password must be at least 16 characters.'
    }
    $passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    try {
        $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer)
        $securePassword.Dispose()
    }
}

$signingSecret = $env:CROPSENSE_SESSION_SECRET
if ([string]::IsNullOrEmpty($signingSecret) -or $signingSecret.Length -lt 32) {
    $secretBytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($secretBytes)
        $signingSecret = [Convert]::ToBase64String($secretBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    } finally {
        [Array]::Clear($secretBytes, 0, $secretBytes.Length)
        $rng.Dispose()
    }
}

try {
    Set-DemoEnvironmentValue 'CROPSENSE_ADMIN_PASSWORD' $password
    Set-DemoEnvironmentValue 'CROPSENSE_SESSION_SECRET' $signingSecret
    Set-DemoEnvironmentValue 'ENVIRONMENT' 'production'
    Set-DemoEnvironmentValue 'CORS_ORIGINS' $frontendOrigin
    Set-DemoEnvironmentValue 'TRUST_PROXY' 'true'
    Set-DemoEnvironmentValue 'ENABLE_DOCS' 'false'
    Set-DemoEnvironmentValue 'LLM_PROVIDER' 'offline'
    Set-DemoEnvironmentValue 'HF_HUB_OFFLINE' '1'
    Set-DemoEnvironmentValue 'MAX_CONCURRENT_INFERENCES' '1'
    Set-DemoEnvironmentValue 'KERAS_HOME' (Join-Path $repoRoot '.cache\keras')

    $apiStdout = Join-Path $runtimeDir 'backend.stdout.log'
    $apiStderr = Join-Path $runtimeDir 'backend.stderr.log'
    $apiArguments = '-m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1 --timeout-keep-alive 30'
    $apiProcess = Start-Process -FilePath $python -ArgumentList $apiArguments -WorkingDirectory $repoRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $apiStdout -RedirectStandardError $apiStderr
    Set-Content -LiteralPath $apiPidFile -Value $apiProcess.Id

    $localReady = $false
    $lastApiError = 'The API has not reported ready yet.'
    for ($attempt = 0; $attempt -lt 180; $attempt++) {
        if ($apiProcess.HasExited) {
            throw "FastAPI exited during startup (exit code $($apiProcess.ExitCode)). Logs are in $runtimeDir."
        }
        try {
            if (Test-ApiReady $localApi) {
                $localReady = $true
                break
            }
            $lastApiError = 'Health response is not yet ready (models or SQLite).'
        } catch {
            $lastApiError = $_.Exception.Message
        }
        Start-Sleep -Seconds 2
    }
    if (-not $localReady) {
        throw "Local API did not become ready: $lastApiError Logs are in $runtimeDir."
    }

    $preflightHeaders = @{
        Origin = $frontendOrigin
        'Access-Control-Request-Method' = 'GET'
        'Access-Control-Request-Headers' = 'content-type'
    }
    $preflight = Invoke-WebRequest -Uri "$localApi/health" -Method Options -Headers $preflightHeaders -UseBasicParsing -TimeoutSec 15
    if ($preflight.Headers['Access-Control-Allow-Origin'] -ne $frontendOrigin) {
        throw 'The local API CORS preflight did not allow the configured Vercel origin.'
    }

    # The backend inherited these secrets. Do not pass them to the unrelated tunnel process.
    [Environment]::SetEnvironmentVariable('CROPSENSE_ADMIN_PASSWORD', $null, 'Process')
    [Environment]::SetEnvironmentVariable('CROPSENSE_SESSION_SECRET', $null, 'Process')
    $tunnelStdout = Join-Path $runtimeDir 'cloudflared.stdout.log'
    $tunnelStderr = Join-Path $runtimeDir 'cloudflared.stderr.log'
    $tunnelProcess = Start-Process -FilePath $cloudflared -ArgumentList 'tunnel --no-autoupdate --url http://127.0.0.1:8000' -PassThru -WindowStyle Hidden -RedirectStandardOutput $tunnelStdout -RedirectStandardError $tunnelStderr
    Set-Content -LiteralPath $tunnelPidFile -Value $tunnelProcess.Id

    $publicUrl = $null
    for ($attempt = 0; $attempt -lt 90; $attempt++) {
        if ($tunnelProcess.HasExited) {
            throw "cloudflared exited during tunnel startup (exit code $($tunnelProcess.ExitCode)). Logs are in $runtimeDir."
        }
        $tunnelOutput = ''
        foreach ($logPath in @($tunnelStdout, $tunnelStderr)) {
            if (Test-Path -LiteralPath $logPath) {
                $tunnelOutput += [IO.File]::ReadAllText($logPath)
            }
        }
        $match = [regex]::Match($tunnelOutput, 'https://[a-z0-9-]+\.trycloudflare\.com', [Text.RegularExpressions.RegexOptions]::IgnoreCase)
        if ($match.Success) {
            $publicUrl = $match.Value
            break
        }
        Start-Sleep -Seconds 2
    }
    if (-not $publicUrl) {
        throw "cloudflared did not report a Quick Tunnel URL. Logs are in $runtimeDir."
    }

    $publicReady = $false
    $lastPublicError = 'The public endpoint has not reported ready yet.'
    for ($attempt = 0; $attempt -lt 120; $attempt++) {
        if ($tunnelProcess.HasExited) {
            throw "cloudflared stopped before public health verification. Logs are in $runtimeDir."
        }
        try {
            if (Test-ApiReady $publicUrl) {
                $publicReady = $true
                break
            }
            $lastPublicError = 'Public health response is not yet ready (models or SQLite).'
        } catch {
            $lastPublicError = $_.Exception.Message
        }
        Start-Sleep -Seconds 2
    }
    if (-not $publicReady) {
        throw "Public API health verification failed: $lastPublicError Logs are in $runtimeDir."
    }

    $publicPreflight = Invoke-WebRequest -Uri "$publicUrl/health" -Method Options -Headers $preflightHeaders -UseBasicParsing -TimeoutSec 30
    if ($publicPreflight.Headers['Access-Control-Allow-Origin'] -ne $frontendOrigin) {
        throw 'The public API CORS preflight did not allow the configured Vercel origin.'
    }
    Set-Content -LiteralPath $urlFile -Value $publicUrl

    Write-Host "Local API ready: $localApi"
    Write-Host "Public API ready: $publicUrl"
    Write-Host "Health: HTTP 200; crop model, soil model, and SQLite are ready."
    Write-Host "CORS: allowed origin is $frontendOrigin"
    Write-Host "Existing SQLite database preserved: $dbPath"
    Write-Host 'To stop both processes: .\stop-demo.ps1'
    Write-Host "Logs and non-secret process records: $runtimeDir"
} catch {
    Stop-StartedProcess $tunnelProcess
    Stop-StartedProcess $apiProcess
    foreach ($path in @($tunnelPidFile, $apiPidFile, $urlFile)) {
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Force
        }
    }
    throw
} finally {
    Restore-DemoEnvironment
    $password = $null
    $signingSecret = $null
}
