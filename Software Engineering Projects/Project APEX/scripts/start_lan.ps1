param([string]$ServerAddress = '0.0.0.0', [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$localDirectory = Join-Path $projectRoot '.local'
New-Item -ItemType Directory -Path $localDirectory -Force | Out-Null
$tokenPath = Join-Path $localDirectory 'pairing-token.txt'
if (-not (Test-Path -LiteralPath $tokenPath)) {
    $tokenBytes = New-Object byte[] 12
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $generator.GetBytes($tokenBytes)
    $generator.Dispose()
    $newToken = [Convert]::ToBase64String($tokenBytes).TrimEnd('=').Replace('+','-').Replace('/','_')
    [System.IO.File]::WriteAllText($tokenPath, $newToken, [System.Text.UTF8Encoding]::new($false))
}
$env:APEX_PAIRING_TOKEN = (Get-Content -LiteralPath $tokenPath -Raw).Trim()
Write-Output 'Pairing token is stored only in .local/pairing-token.txt. Keep this file private.'
Push-Location (Join-Path $projectRoot 'server')
try { python -u -m app --lan --host $ServerAddress --port $Port }
finally { Pop-Location }
