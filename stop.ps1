. (Join-Path $PSScriptRoot 'scripts/server-common.ps1')
Invoke-WithServerLock {
    $state = Get-ServerState
    if (!$state) { Write-Output 'Server is stopped.'; return }
    Stop-Process -Id $state.pid -PassThru | Wait-Process -Timeout 30
    Write-Output "Stopped llama-server PID $($state.pid)"

}
