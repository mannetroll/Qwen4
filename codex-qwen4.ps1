$ErrorActionPreference = 'Stop'

$projectDirectory = Convert-Path -LiteralPath '.'
$codexCommand = Get-Command codex -ErrorAction SilentlyContinue
if (!$codexCommand) {
    throw 'Codex CLI was not found on PATH.'
}

$serverUrl = 'http://127.0.0.1:8000'
try {
    $health = Invoke-RestMethod "$serverUrl/health" -TimeoutSec 3
} catch {
    $health = $null
}
if ($health.status -ne 'ok') {
    & 'C:\Dev\Qwen4\start.ps1' -NoBrowser
}

$modelId = 'qwen4-35b-a3b-ud-iq4-xs'
$models = Invoke-RestMethod "$serverUrl/v1/models" -TimeoutSec 5
$model = $models.data | Where-Object { $_.id -eq $modelId } | Select-Object -First 1
$contextWindow = [int]$model.meta.n_ctx
if (!$model -or $contextWindow -le 0) {
    throw "Could not read the active context window for $modelId from $serverUrl/v1/models."
}
$compactLimit = [math]::Min(24000, [math]::Floor($contextWindow / 2))
Write-Host "Local model: $modelId ($contextWindow-token server context)"

$arguments = @(
    '--cd', $projectDirectory,
    '-m', $modelId,
    '-c', 'features.prefer_mxc=true',
    '-c', 'model_provider=qwen4_local',
    '-c', 'model_providers.qwen4_local.name=FRACTAL Qwen4',
    '-c', "model_providers.qwen4_local.base_url=$serverUrl/v1",
    '-c', 'model_providers.qwen4_local.wire_api=responses',
    '-c', 'model_providers.qwen4_local.supports_websockets=false',
    '-c', 'model_providers.qwen4_local.requires_openai_auth=false',
    '-c', "model_context_window=$contextWindow",
    '-c', "model_auto_compact_token_limit=$compactLimit",
    '-c', 'model_auto_compact_token_limit_scope=total',
    '-c', 'tool_output_token_limit=4096',
    '-c', 'web_search=disabled'
)

$previousUvCache = $env:UV_CACHE_DIR
try {
    if (!$previousUvCache) {
        $env:UV_CACHE_DIR = Join-Path $projectDirectory '.uv-cache'
    }
    & $codexCommand @arguments
} finally {
    $env:UV_CACHE_DIR = $previousUvCache
}
