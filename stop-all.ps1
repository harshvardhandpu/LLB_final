$ErrorActionPreference = 'Stop'
$runDir = Join-Path $PSScriptRoot '.run'

foreach ($name in @('frontend', 'backend', 'auth', 'ai', 'mongo')) {
    $pidFile = Join-Path $runDir "$name.windows.pid"
    if (!(Test-Path $pidFile)) { continue }
    $record = @(Get-Content -LiteralPath $pidFile)
    if ($record.Count -ge 2 -and $record[0] -match '^[1-9][0-9]*$') {
        $process = Get-Process -Id $record[0] -ErrorAction SilentlyContinue
        if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq $record[1]) {
            Write-Host "Stopping $name (PID $($process.Id))"
            Stop-Process -Id $process.Id -Force
        }
    }
    Remove-Item -LiteralPath $pidFile
}
