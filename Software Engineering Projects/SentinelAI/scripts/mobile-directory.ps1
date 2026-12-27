# The newest prepared phone-test folder. Older folders keep their own records and accounts.
function Get-SentinelMobileDirectory {
    $newest = Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot '../.local') -Directory -Filter 'mobile-test-*' |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'connection.json') } |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $newest) { throw 'No phone-test folder is prepared yet. Follow docs/MOBILE_TEST.md.' }
    return $newest.FullName
}
