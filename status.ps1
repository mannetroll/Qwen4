param([switch]$Watch)
. (Join-Path $PSScriptRoot 'scripts/server-common.ps1')
do {
    $state = Get-ServerState
    if ($state) {
        $status = try { (Invoke-RestMethod "$($state.url)/health" -TimeoutSec 2).status } catch { 'unreachable' }
        $state | Add-Member -NotePropertyName health -NotePropertyValue $status -PassThru | Format-List
        $perf = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory -ErrorAction SilentlyContinue
        $perf | Where-Object Name -Like "pid_$($state.pid)_*" |
            Select-Object Name, DedicatedUsage, SharedUsage | Format-Table
    } else { Write-Output 'Server is stopped.' }
    & nvidia-smi --query-gpu=name,memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw --format=csv
    if ($Watch) { Start-Sleep -Seconds 2 }
} while ($Watch)
