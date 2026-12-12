param([switch]$Quick)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run setup.ps1 first.' }
$env:QWEN_BENCH_PWSH = (Get-Process -Id $PID).Path
$arguments = @()
if ($Quick) { $arguments += '--quick' }
& $python (Join-Path $PSScriptRoot 'benchmark.py') @arguments
if ($LASTEXITCODE) { throw "Benchmark exited with code $LASTEXITCODE" }
