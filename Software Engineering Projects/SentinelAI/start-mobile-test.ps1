param([string]$Directory)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts/mobile-directory.ps1')
if (-not $Directory) { $Directory = Get-SentinelMobileDirectory }
Set-Location -LiteralPath $PSScriptRoot
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:HF_HUB_OFFLINE = '1'
& (Join-Path $PSScriptRoot '.local/runtime/Scripts/python.exe') -m backend.mobile --directory $Directory serve
exit $LASTEXITCODE
