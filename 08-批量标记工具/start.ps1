param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$toolDir = $PSScriptRoot
$runtimePath = Join-Path $toolDir 'runtime.json'
$runtime = $null
if (Test-Path -LiteralPath $runtimePath) {
    try {
        $candidate = Get-Content -LiteralPath $runtimePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $health = Invoke-RestMethod -Uri ($candidate.url + 'health') -TimeoutSec 2
        if ($health.app -eq 'realism-review') { $runtime = $candidate }
    } catch {}
}
if (-not $runtime) {
    $pythonPath = (& python -c "import sys; print(sys.executable)").Trim()
    if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Python executable was not found.' }
    $serverPath = Join-Path $toolDir 'server.py'
    $launchTime = Get-Date
    $process = Start-Process -FilePath $pythonPath -ArgumentList @(('"{0}"' -f $serverPath)) -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $toolDir 'server.stdout.log') -RedirectStandardError (Join-Path $toolDir 'server.stderr.log')
    for ($attempt = 0; $attempt -lt 50; $attempt++) {
        Start-Sleep -Milliseconds 100
        if ($process.HasExited) { throw 'Review server could not start. See server.stderr.log.' }
        if (Test-Path -LiteralPath $runtimePath) {
            try {
                $candidate = Get-Content -LiteralPath $runtimePath -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($candidate.pid -eq $process.Id) {
                    $health = Invoke-RestMethod -Uri ($candidate.url + 'health') -TimeoutSec 2
                    if ($health.app -eq 'realism-review') { $runtime = $candidate; break }
                }
            } catch {}
        }
    }
    if (-not $runtime) { throw 'Review server is not ready. See server.stderr.log.' }
}
Write-Output $runtime.url
if (-not $NoBrowser) { Start-Process $runtime.url }
