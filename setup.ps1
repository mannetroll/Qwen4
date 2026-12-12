param([switch]$RuntimeOnly, [switch]$ModelOnly, [switch]$Verify)
$ErrorActionPreference = 'Stop'
if ($RuntimeOnly -and $ModelOnly) { throw 'Choose at most one setup mode.' }
$install = Get-Content -Raw (Join-Path $PSScriptRoot 'config/install.json') | ConvertFrom-Json

function Get-VerifiedFile($Url, $Path, [long]$Bytes, $Sha256) {
    $partial = "$Path.part"
    if (Test-Path -LiteralPath $Path) {
        if ((Get-Item -LiteralPath $Path).Length -ne $Bytes) { throw "Unexpected length for $Path" }
        if ($Verify -and (Get-FileHash -LiteralPath $Path).Hash -ne $Sha256) {
            throw "SHA-256 mismatch for $Path"
        }
        return
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Path) | Out-Null
    if (!(Test-Path -LiteralPath $partial) -or (Get-Item -LiteralPath $partial).Length -lt $Bytes) {
        & curl.exe --fail --location --retry 4 --retry-delay 2 --connect-timeout 20 --continue-at - --output $partial $Url
        if ($LASTEXITCODE) { throw "Download paused. Run setup again to resume $partial (curl $LASTEXITCODE)." }
    }
    if ((Get-Item -LiteralPath $partial).Length -ne $Bytes -or (Get-FileHash -LiteralPath $partial).Hash -ne $Sha256) {
        throw "Verification failed for $partial. Move the partial file aside before retrying."
    }
    Move-Item -LiteralPath $partial -Destination $Path
    Write-Output "Verified SHA-256 for $Path"
}

foreach ($folder in 'bin/downloads','models','logs','benchmarks') {
    New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot $folder) | Out-Null
}
if (!$ModelOnly) {
    $runtimePath = Join-Path $PSScriptRoot $install.runtime_dir
    $marker = Join-Path $runtimePath '.installed'
    if ($Verify -or !(Test-Path -LiteralPath $marker) -or !(Test-Path (Join-Path $runtimePath 'llama-server.exe'))) {
        foreach ($asset in $install.archives) {
            $archive = Join-Path $PSScriptRoot ('bin/downloads/' + ($asset.url -split '/')[-1])
            Get-VerifiedFile $asset.url $archive $asset.bytes $asset.sha256
            if (!(Test-Path -LiteralPath $marker) -or !(Test-Path (Join-Path $runtimePath 'llama-server.exe'))) {
                New-Item -ItemType Directory -Force -Path $runtimePath | Out-Null
                & tar.exe -xf $archive -C $runtimePath
                if ($LASTEXITCODE) { throw "Extraction failed for $archive" }
            }
        }
        $serverExe = Join-Path $runtimePath 'llama-server.exe'
        & $serverExe --list-devices
        if ($LASTEXITCODE) { throw 'llama-server device enumeration failed.' }
        Set-Content -LiteralPath $marker -Value $install.runtime
    }
    $venv = Join-Path $PSScriptRoot '.venv'
    $python = Join-Path $venv 'Scripts/python.exe'
    if (!(Test-Path -LiteralPath $python)) {
        & uv venv --python 3.13 --managed-python $venv
        if ($LASTEXITCODE) { throw 'uv venv failed.' }
    }
    & uv pip sync --python $python (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE) { throw 'uv pip sync failed.' }
}
if (!$RuntimeOnly) {
    foreach ($asset in $install.model_files) {
        $url = "https://huggingface.co/$($install.model_repo)/resolve/$($install.model_revision)/$($asset.file)"
        Get-VerifiedFile $url (Join-Path $PSScriptRoot ('models/' + $asset.file)) $asset.bytes $asset.sha256
    }
}
