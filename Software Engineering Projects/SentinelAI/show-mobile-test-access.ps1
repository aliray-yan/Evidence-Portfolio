param([string]$Directory)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts/mobile-directory.ps1')
if (-not $Directory) { $Directory = Get-SentinelMobileDirectory }
. (Join-Path $PSScriptRoot 'scripts/secret-storage.ps1')
$path = Join-Path ([IO.Path]::Combine($PSScriptRoot, $Directory)) 'test-access.dpapi'
$address = (Get-Content -Raw -LiteralPath (Join-Path ([IO.Path]::Combine($PSScriptRoot, $Directory)) 'connection.json') | ConvertFrom-Json).ip
$credentials = (Unprotect-SentinelSecret ([IO.File]::ReadAllText($path))) | ConvertFrom-Json
try {
    Write-Host $credentials.scope
    Write-Host ('Open on both phone and desktop: ' + "https://${address}:8443")
    foreach ($account in $credentials.accounts) {
        Write-Host ("`n" + $account.role + ': ' + $account.email)
        Write-Host ('Password: ' + $account.password)
    }
    Write-Host "`nDo not paste these passwords into chat or share them. Remove the temporary CA from your phone after testing."
    Read-Host 'Press Enter to close this window' | Out-Null
} finally { $credentials = $null }
