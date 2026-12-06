param([switch]$FullResolution)
. (Join-Path $PSScriptRoot 'env.ps1')
$AndroidActiveTask = Get-CimInstance Win32_Process -Filter "Name='qemu-system-x86_64.exe'" |
    Where-Object { $_.CommandLine -match ('-avd\s+"?' + [regex]::Escape($AndroidAvdTask) + '("|\s|$)') }
if ($AndroidActiveTask) { throw 'Close the CAR DSP LAB emulator before changing its display profile.' }
$AndroidAvdRootTask = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android\avd' }
$AndroidConfigTask = Join-Path $AndroidAvdRootTask "$AndroidAvdTask.avd\config.ini"
if (-not (Test-Path -LiteralPath $AndroidConfigTask)) { throw 'Create the test AVD with setup_sdk.ps1 first.' }
$AndroidConfigBackupTask = Join-Path $AndroidProjectTask 'backups\android_emulator_before_20261018.ini'
if (-not (Test-Path -LiteralPath $AndroidConfigBackupTask)) {
    Copy-Item -LiteralPath $AndroidConfigTask -Destination $AndroidConfigBackupTask
}
$AndroidConfigLinesTask = @(Get-Content -LiteralPath $AndroidConfigTask)
$AndroidTuningTask = @{
    'hw.lcd.width' = $(if ($FullResolution) { '1080' } else { '720' })
    'hw.lcd.height' = $(if ($FullResolution) { '2400' } else { '1600' })
    'hw.lcd.density' = $(if ($FullResolution) { '420' } else { '280' })
    'hw.cpu.ncore' = '4'; 'hw.ramSize' = '4096'
    'hw.gpu.enabled' = 'yes'; 'hw.gpu.mode' = 'auto'
    'hw.camera.back' = 'none'; 'hw.camera.front' = 'none'
    'hw.audioInput' = 'no'; 'hw.audioOutput' = 'yes'
    'hw.initialOrientation' = 'landscape'
}
foreach ($AndroidSettingTask in $AndroidTuningTask.GetEnumerator()) {
    $AndroidPatternTask = '^' + [regex]::Escape($AndroidSettingTask.Key) + '\s*='
    $AndroidConfigLinesTask = @($AndroidConfigLinesTask | Where-Object { $_ -notmatch $AndroidPatternTask }) +
        ($AndroidSettingTask.Key + '=' + $AndroidSettingTask.Value)
}
$AndroidConfigTextTask = ($AndroidConfigLinesTask -join "`r`n") + "`r`n"
if ([IO.File]::ReadAllText($AndroidConfigTask) -ne $AndroidConfigTextTask) {
    [IO.File]::WriteAllText($AndroidConfigTask, $AndroidConfigTextTask, [Text.Encoding]::ASCII)
}
Write-Output $(if ($FullResolution) { 'Emulator: 1080x2400 / 420 dpi (full resolution).' } else { 'Emulator: 720x1600 / 280 dpi (same logical layout, 56% fewer pixels).' })
