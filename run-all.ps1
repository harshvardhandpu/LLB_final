$ErrorActionPreference = 'Stop'

$runDir = Join-Path $PSScriptRoot '.run'
$logDir = Join-Path $runDir 'logs'
$mongoData = Join-Path $runDir 'mongo-data'
$python = Join-Path $PSScriptRoot '.ai-venv/Scripts/python.exe'

function Test-LocalPort([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $client.Connect('127.0.0.1', $Port)
        return $true
    } catch [System.Net.Sockets.SocketException] {
        return $false
    } finally {
        $client.Dispose()
    }
}

function Get-ServiceProcess([string]$Name) {
    $pidFile = Join-Path $runDir "$Name.windows.pid"
    if (!(Test-Path $pidFile)) { return }
    $record = @(Get-Content -LiteralPath $pidFile)
    if ($record.Count -lt 2 -or $record[0] -notmatch '^[1-9][0-9]*$') { return }
    $process = Get-Process -Id $record[0] -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq $record[1]) {
        return $process
    }
}

function Start-ServiceProcess([string]$Name, [string]$Executable, [string[]]$Arguments, [string]$Directory, [int]$Port) {
    if (Get-ServiceProcess $Name) {
        Write-Host "$Name is already running."
        return
    }
    Write-Host "Starting $Name..."
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $Directory `
        -RedirectStandardOutput (Join-Path $logDir "$Name.log") `
        -RedirectStandardError (Join-Path $logDir "$Name.error.log") -WindowStyle Hidden -PassThru
    @($process.Id, $process.StartTime.ToUniversalTime().Ticks, $Port) |
        Set-Content -LiteralPath (Join-Path $runDir "$Name.windows.pid")
}

function Wait-Service([string]$Name, [int]$Seconds, [string]$Url, [int]$Port) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        if ($Url) {
            try {
                $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
                return $response.Content
            } catch {
                # The service can take a few seconds to bind its socket.
            }
        } elseif (Test-LocalPort $Port) {
            return
        }
        if (!(Get-ServiceProcess $Name)) { break }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $deadline)
    throw "$Name failed to become ready. See $logDir/$Name.error.log"
}

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE."
    }
}

$aiPort = if ($env:AI_PORT) { [int]$env:AI_PORT } else { 5000 }
$authPort = if ($env:AUTH_PORT) { [int]$env:AUTH_PORT } else { 5001 }
$backendPort = if ($env:BACKEND_PORT) { [int]$env:BACKEND_PORT } else { 8080 }
$frontendPort = if ($env:FRONTEND_PORT) { [int]$env:FRONTEND_PORT } else { 3000 }
$mongoPort = if ($env:MONGO_PORT) { [int]$env:MONGO_PORT } else { 27017 }
$database = if ($env:MONGO_DATABASE) { $env:MONGO_DATABASE } else { 'llb_mini' }
$ports = @{ ai = $aiPort; auth = $authPort; backend = $backendPort; frontend = $frontendPort }
foreach ($name in $ports.Keys) {
    if (Get-ServiceProcess $name) {
        $record = @(Get-Content -LiteralPath (Join-Path $runDir "$name.windows.pid"))
        if ($record.Count -lt 3 -or $record[2] -ne $ports[$name]) {
            throw "$name is already running with another configuration. Run .\stop-all.ps1 before changing ports."
        }
    } elseif (Test-LocalPort $ports[$name]) {
        throw "Port $($ports[$name]) is already in use. Stop the other $name service or choose a different port."
    }
}

Get-Command python, java, mvn, node, npm -ErrorAction Stop | Out-Null
if (!(Test-LocalPort $mongoPort) -and !(Get-Command mongod -ErrorAction SilentlyContinue)) {
    throw "No MongoDB is listening on port $mongoPort and mongod was not found."
}

$originalEnv = @{}
$envNames = @('JWT_SECRET_KEY', 'MONGO_URI', 'AI_PORT', 'AUTH_PORT', 'AI_HOST', 'AUTH_HOST',
    'PYTHONUNBUFFERED', 'FLASK_DEBUG', 'AUTH_SERVICE_URL', 'BACKEND_URL')
foreach ($name in $envNames) {
    $originalEnv[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

Push-Location $PSScriptRoot
try {
    New-Item -ItemType Directory -Force -Path $logDir, $mongoData | Out-Null
    if (!$env:JWT_SECRET_KEY) {
        $secretFile = Join-Path $runDir 'jwt-secret'
        if (!(Test-Path $secretFile) -or (Get-Item $secretFile).Length -eq 0) {
            $secret = Invoke-Checked 'python' @('-c', 'import secrets; print(secrets.token_hex(32))')
            Set-Content -LiteralPath $secretFile -Value $secret -Encoding Ascii
        }
        $env:JWT_SECRET_KEY = (Get-Content -LiteralPath $secretFile -Raw).Trim()
    }
    if ([Text.Encoding]::UTF8.GetByteCount($env:JWT_SECRET_KEY) -lt 32) {
        throw 'JWT_SECRET_KEY must be at least 32 UTF-8 bytes.'
    }
    $env:MONGO_URI = "mongodb://127.0.0.1:${mongoPort}/$database"
    $env:AI_PORT = [string]$aiPort
    $env:AUTH_PORT = [string]$authPort
    $env:AI_HOST = '127.0.0.1'
    $env:AUTH_HOST = '127.0.0.1'
    $env:PYTHONUNBUFFERED = '1'
    $env:FLASK_DEBUG = '0'
    $env:AUTH_SERVICE_URL = "http://127.0.0.1:$authPort"
    $env:BACKEND_URL = "http://127.0.0.1:$backendPort"

    if (!(Test-Path $python)) { Invoke-Checked 'python' @('-m', 'venv', '.ai-venv') }
    if ($env:SKIP_MODEL_LOAD -eq '1') {
        Invoke-Checked $python @('-m', 'pip', 'install', '-q', 'Flask>=3,<4', 'Flask-CORS>=4')
    } else {
        Invoke-Checked $python @('-m', 'pip', 'install', '-q', '-r', 'ai-service-python/requirements.txt')
    }
    Invoke-Checked $python @('-m', 'pip', 'install', '-q', '-r', 'auth-service-python/requirements.txt')
    if (!(Get-ServiceProcess 'frontend') -and !(Test-Path 'frontend/node_modules')) {
        Invoke-Checked 'npm.cmd' @('--prefix', 'frontend', 'ci')
    }
    if (!(Get-ServiceProcess 'backend')) {
        Invoke-Checked 'mvn.cmd' @('-q', '-B', '-f', 'backend-springboot/pom.xml', '-DskipTests', 'package')
    }

    if (Test-LocalPort $mongoPort) {
        Write-Host "Using MongoDB on port $mongoPort."
    } else {
        Start-ServiceProcess 'mongo' 'mongod' @('--bind_ip', '127.0.0.1', '--port', $mongoPort, '--dbpath', '.run/mongo-data') $PSScriptRoot $mongoPort
        Wait-Service -Name 'mongo' -Seconds 30 -Port $mongoPort
    }
    Start-ServiceProcess 'ai' $python @('ai-service-python/app/main.py') $PSScriptRoot $aiPort
    Start-ServiceProcess 'auth' $python @('auth-service-python/app.py') $PSScriptRoot $authPort
    $javaArgs = @('-jar', 'backend-springboot/target/legal-document-analyzer-1.0.0.jar',
        '--server.address=127.0.0.1', "--server.port=$backendPort",
        "--spring.data.mongodb.uri=$env:MONGO_URI", "--ai.service.url=http://127.0.0.1:$aiPort")
    Start-ServiceProcess 'backend' 'java' $javaArgs $PSScriptRoot $backendPort
    $nodeArgs = @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', $frontendPort, '--strictPort')
    Start-ServiceProcess 'frontend' 'node' $nodeArgs (Join-Path $PSScriptRoot 'frontend') $frontendPort

    Wait-Service -Name 'auth' -Seconds 30 -Url "$env:AUTH_SERVICE_URL/api/auth/health" | Out-Null
    Wait-Service -Name 'backend' -Seconds 60 -Url "$env:BACKEND_URL/api/documents/health" | Out-Null
    Wait-Service -Name 'frontend' -Seconds 30 -Url "http://127.0.0.1:$frontendPort" | Out-Null
    $health = Wait-Service -Name 'ai' -Seconds 600 -Url "http://127.0.0.1:$aiPort/health" | ConvertFrom-Json
    Write-Host "Open http://127.0.0.1:$frontendPort (analysis mode: $($health.analysis_mode))"
    Write-Host "Logs: $logDir"
    Write-Host 'To stop this stack: .\stop-all.ps1'
} finally {
    Pop-Location
    foreach ($name in $envNames) {
        [Environment]::SetEnvironmentVariable($name, $originalEnv[$name], 'Process')
    }
}
