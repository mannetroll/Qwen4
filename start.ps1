param(
    [string]$Config = (Join-Path $PSScriptRoot 'config/server.json'),
    [switch]$NoBrowser
)
. (Join-Path $PSScriptRoot 'scripts/server-common.ps1')
Invoke-WithServerLock {
    $settings = Get-Content -Raw -LiteralPath $Config | ConvertFrom-Json
    if ($settings.host -ne '127.0.0.1') { throw 'Use an SSH loopback tunnel for LAN access. See README.md.' }

    $configPath = (Resolve-Path -LiteralPath $Config).Path
    $configHash = (Get-FileHash -LiteralPath $configPath).Hash
    $existing = Get-ServerState
    if ($existing) {
        if ($existing.config_path -ne $configPath -or
            $existing.config_sha256 -ne $configHash) {
            throw 'Stop the running server before applying a different configuration.'
        }
        $url = $existing.url
        $process = Get-Process -Id $existing.pid
        $state = $existing
    } else {
        if (Get-NetTCPConnection -LocalPort $settings.port -State Listen -ErrorAction SilentlyContinue) {
            throw "Port $($settings.port) already has a listener."
        }
        $model = Join-Path $root ('models/' + $install.model_files[0].file)
        foreach ($asset in $install.model_files) {
            $path = Join-Path $root ('models/' + $asset.file)
            if (!(Test-Path -LiteralPath $path) -or (Get-Item -LiteralPath $path).Length -ne $asset.bytes) {
                throw "Model missing or incomplete. Run setup.ps1. File $path"
            }
        }
        if (!(Test-Path -LiteralPath $serverExe)) { throw 'Run setup.ps1 to install llama.cpp.' }
        $url = "http://127.0.0.1:$($settings.port)"
        $cli = @(
            '--model', ('"' + $model + '"'), '--alias', $settings.alias, '--host', '127.0.0.1',
            '--port', $settings.port, '--ctx-size', $settings.context, '--parallel', '1',
            '--device', 'CUDA0', '--fit', 'off', '--n-gpu-layers', $settings.gpu_layers,
            '--threads', $settings.threads, '--threads-batch', $settings.threads,
            '--batch-size', $settings.batch, '--ubatch-size', $settings.ubatch,
            '--flash-attn', $settings.flash_attention, '--cache-type-k', $settings.cache_k,
            '--cache-type-v', $settings.cache_v, '--load-mode', 'mmap', '--lazy-mode', 'on',
            '--override-tensor', 'per_layer_token_embd=CPU', '--jinja', '--no-context-shift', '--verbosity', '4', '--cors-origins', 'localhost'
        )
        if ($settings.cpu_expert_layers -gt 0) { $cli += @('--n-cpu-moe', $settings.cpu_expert_layers) }
        if ($settings.mtp_depth -gt 0) {
            $cli += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', $settings.mtp_depth)
        } else {
            $cli += @('--spec-type', 'none')
        }
        if ($settings.api_key_file) {
            $keyFile = (Resolve-Path -LiteralPath (Join-Path $root $settings.api_key_file)).Path
            $cli += @('--api-key-file', ('"' + $keyFile + '"'))
        }
        New-Item -ItemType Directory -Force -Path (Join-Path $root 'logs') | Out-Null
        $logPrefix = Join-Path $root ('logs/server-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $process = Start-Process -FilePath $serverExe -ArgumentList $cli -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$logPrefix.out.log" -RedirectStandardError "$logPrefix.err.log"
        $state = [ordered]@{
            pid = $process.Id
            executable = $serverExe
            start_ticks = $process.StartTime.ToUniversalTime().Ticks.ToString()
            config_path = $configPath
            config_sha256 = $configHash
            url = $url
            log_prefix = $logPrefix
            load_seconds = $null
        }
        Set-ServerState $state
    }
    $deadline = (Get-Date).AddMinutes(5)
    while ((Get-Date) -lt $deadline) {
        if ($process.HasExited) {
            Get-Content -ErrorAction SilentlyContinue -LiteralPath "$($state.log_prefix).err.log" -Tail 25 | Write-Host
            throw "llama-server exited with code $($process.ExitCode). Log $($state.log_prefix).err.log"
        }
        $status = try { (Invoke-RestMethod "$url/health" -TimeoutSec 2).status } catch { $null }
        if ($status -eq 'ok') {
            $listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort $settings.port -State Listen
            if ($listener.OwningProcess -ne $process.Id) { throw "Port $($settings.port) belongs to another process." }
            if ($timer) {
                $state.load_seconds = [math]::Round($timer.Elapsed.TotalSeconds, 3)
                Set-ServerState $state
                $gpuRows = & nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits
                $free = $gpuRows | Select-Object -First 1
                if ($free -match '^\s*(\d+)\s*$' -and [int]$Matches[1] -lt $settings.min_free_vram_mib) {
                    Stop-Process -Id $process.Id
                    throw "Free VRAM ${free} MiB is below the configured headroom. Reduce memory usage or change the profile."
                }
            }
            Write-Output "Server ready at $url (PID $($process.Id))"
            if (!$NoBrowser) { Start-Process $url }
            return
        }
        Start-Sleep -Milliseconds 400
    }
    if ($timer -and !$process.HasExited) { Stop-Process -Id $process.Id }
    throw "Server health timed out. Log $($state.log_prefix).err.log"

}
