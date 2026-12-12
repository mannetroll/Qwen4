$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$install = Get-Content -Raw (Join-Path $root 'config/install.json') | ConvertFrom-Json
$runtimePath = Join-Path $root $install.runtime_dir
$serverExe = Join-Path $runtimePath 'llama-server.exe'
$statePath = Join-Path $root 'logs/server-state.json'

function Invoke-WithServerLock([scriptblock]$Action) {
    $mutex = [Threading.Mutex]::new($false, 'Local\FRACTAL-Qwen4-Server')
    $acquired = $false
    try {
        try { $acquired = $mutex.WaitOne([TimeSpan]::FromMinutes(6)) }
        catch [Threading.AbandonedMutexException] { $acquired = $true }
        if (!$acquired) { throw 'Timed out waiting for the server lifecycle lock.' }
        & $Action
    } finally {
        if ($acquired) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}

function Set-ServerState($State) {
    $temporary = "$statePath.tmp"
    [IO.File]::WriteAllText($temporary, ($State | ConvertTo-Json))
    [IO.File]::Move($temporary, $statePath, $true)
}

function Get-ServerState {
    if (!(Test-Path -LiteralPath $statePath)) { return }
    $saved = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
    $running = Get-Process -Id $saved.pid -ErrorAction SilentlyContinue
    if ($running -and $running.Path -eq $saved.executable -and
        $running.StartTime.ToUniversalTime().Ticks.ToString() -eq $saved.start_ticks) { $saved }
}
