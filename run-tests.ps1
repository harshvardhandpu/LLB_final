# Runs every automated test in the project on Windows. No MongoDB or AI model download needed.
#   .\run-tests.ps1                 -> all suites
#   .\run-tests.ps1 -Only python    -> AI + auth service tests
#   .\run-tests.ps1 -Only backend   -> Spring Boot JUnit tests
#   .\run-tests.ps1 -Only frontend  -> frontend tests, lint and build
param([string]$Only = "all")

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv = Join-Path $Root ".ai-venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Failed = @()

function Run-Python {
    Write-Host "=== Python: AI service + auth service ==="
    if (!(Test-Path $Py)) { python -m venv $Venv }
    & $Py -m pip install -q -r "$Root\requirements-test.txt"
    if ($LASTEXITCODE -ne 0) { $script:Failed += "python-install"; return }
    & $Py -m pytest -q "$Root\ai-service-python\tests"
    if ($LASTEXITCODE -ne 0) { $script:Failed += "ai-service" }
    & $Py -m pytest -q "$Root\auth-service-python\tests"
    if ($LASTEXITCODE -ne 0) { $script:Failed += "auth-service" }
}

function Run-Backend {
    Write-Host "=== Spring Boot backend (JUnit) ==="
    Push-Location "$Root\backend-springboot"
    mvn -q -B test
    if ($LASTEXITCODE -ne 0) { $script:Failed += "backend" }
    Pop-Location
}

function Run-Frontend {
    Write-Host "=== Frontend tests, lint and build ==="
    Push-Location "$Root\frontend"
    if (!(Test-Path "node_modules")) { npm ci }
    npm test
    if ($LASTEXITCODE -ne 0) { $script:Failed += "frontend-tests" }
    npm run lint
    if ($LASTEXITCODE -ne 0) { $script:Failed += "frontend-lint" }
    npm run build
    if ($LASTEXITCODE -ne 0) { $script:Failed += "frontend-build" }
    Pop-Location
}

switch ($Only) {
    "python"   { Run-Python }
    "backend"  { Run-Backend }
    "frontend" { Run-Frontend }
    "all"      { Run-Python; Run-Backend; Run-Frontend }
    default    { Write-Host "Unknown suite: $Only (use all|python|backend|frontend)"; exit 2 }
}

Write-Host ""
if ($Failed.Count -eq 0) { Write-Host "ALL TESTS PASSED ($Only)" -ForegroundColor Green }
else { Write-Host "FAILED: $($Failed -join ', ')" -ForegroundColor Red; exit 1 }
