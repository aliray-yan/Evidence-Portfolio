param(
    [string]$Godot = '',
    [string]$AndroidSdk = $env:ANDROID_HOME,
    [string]$JavaSdk = $env:JAVA_HOME,
    [string]$Project = 'simulator',
    [string]$Output = 'apex-racing-debug.apk'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $Godot) { $Godot = Join-Path $projectRoot '.tools\godot\Godot_v4.6.3-stable_win64_console.exe' }
if (-not (Test-Path -LiteralPath $Godot)) { throw 'Install Godot 4.6.3 or pass -Godot with its console executable path.' }
if (-not (Test-Path -LiteralPath (Join-Path $AndroidSdk 'platform-tools\adb.exe'))) { throw 'Set ANDROID_HOME to the Android SDK directory.' }
if (-not (Test-Path -LiteralPath (Join-Path $JavaSdk 'bin\java.exe'))) { throw 'Set JAVA_HOME to a JDK directory (17 recommended).' }
$editorDirectory = Join-Path (Split-Path -Parent $Godot) 'editor_data'
if (-not (Test-Path -LiteralPath (Join-Path (Split-Path -Parent $Godot) '_sc_'))) { throw 'This helper uses a portable Godot editor. Create an _sc_ marker beside the editor first, then run an import.' }
$settingsPath = Join-Path $editorDirectory 'editor_settings-4.6.tres'
if (-not (Test-Path -LiteralPath $settingsPath)) { throw 'Run Godot headless editor import first to create portable settings.' }
$settings = Get-Content -LiteralPath $settingsPath -Raw
foreach ($setting in @(@('export/android/android_sdk_path', $AndroidSdk), @('export/android/java_sdk_path', $JavaSdk))) {
    $line = $setting[0] + ' = "' + $setting[1].Replace('\','/') + '"'
    $pattern = '(?m)^' + [regex]::Escape($setting[0]) + ' = .*$'
    if ([regex]::IsMatch($settings, $pattern)) { $settings = [regex]::Replace($settings, $pattern, $line) } else { $settings += "`n" + $line + "`n" }
}
[System.IO.File]::WriteAllText($settingsPath, $settings, [System.Text.UTF8Encoding]::new($false))
$templateSource = Join-Path $env:APPDATA 'Godot\export_templates\4.6.3.stable'
$templateTarget = Join-Path $editorDirectory 'export_templates\4.6.3.stable'
New-Item -ItemType Directory -Path $templateTarget -Force | Out-Null
foreach ($templateName in @('android_debug.apk','android_release.apk','version.txt')) {
    if (-not (Test-Path -LiteralPath (Join-Path $templateTarget $templateName))) {
        Copy-Item -LiteralPath (Join-Path $templateSource $templateName) -Destination (Join-Path $templateTarget $templateName)
    }
}
New-Item -ItemType Directory -Path (Join-Path $projectRoot 'artifacts') -Force | Out-Null
& $Godot --headless --path (Join-Path $projectRoot $Project) --export-debug Android (Join-Path $projectRoot "artifacts\$Output")
if ($LASTEXITCODE -ne 0) { throw "Godot export failed with exit code $LASTEXITCODE" }
