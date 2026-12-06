param([switch]$Restore, [switch]$ValidateOnly)
. (Join-Path $PSScriptRoot 'env.ps1')
$SystemSerialTask = 'emulator-5580'
$SystemAdbTask = Join-Path $AndroidSdkTask 'platform-tools/adb.exe'
function Invoke-SystemAdb {
    param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Arguments)
    $SystemNativePreferenceTask = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $SystemNativeOutputTask = @(& $SystemAdbTask -s $SystemSerialTask @Arguments 2>&1); $SystemNativeExitTask = $LASTEXITCODE }
    finally { $ErrorActionPreference = $SystemNativePreferenceTask }
    $SystemNativeOutputTask | Out-File "$AndroidLogTask/system_dsp_install.log" -Append -Encoding utf8
    if ($SystemNativeExitTask -ne 0) { throw "Dedicated emulator command failed: $($Arguments[0])" }
}
$SystemAvdTask = @(& $SystemAdbTask -s $SystemSerialTask emu avd name)
if ('car_dsp_system_api36' -notin $SystemAvdTask) { throw 'This installer only modifies the dedicated car_dsp_system_api36 AVD.' }
if ((& $SystemAdbTask -s $SystemSerialTask shell getprop ro.build.type).Trim() -ne 'userdebug') { throw 'A userdebug test image is required.' }
$SystemFingerprintTask='google/sdk_gphone64_x86_64/emu64xa:16/BE2A.250530.026.F3/13894323:userdebug/dev-keys'
if ((& $SystemAdbTask -s $SystemSerialTask shell getprop ro.build.fingerprint).Trim() -ne $SystemFingerprintTask -or
    (& $SystemAdbTask -s $SystemSerialTask shell getprop ro.vendor.build.fingerprint).Trim() -ne $SystemFingerprintTask) { throw 'Unknown system image build; no system files were changed.' }
& $SystemAdbTask -s $SystemSerialTask root | Out-File "$AndroidLogTask/system_dsp_install.log" -Encoding utf8
& $SystemAdbTask -s $SystemSerialTask wait-for-device
if ((& $SystemAdbTask -s $SystemSerialTask shell id -u).Trim() -ne '0') { throw 'Dedicated emulator root did not start.' }
Invoke-SystemAdb remount
& $SystemAdbTask -s $SystemSerialTask shell test -w /vendor/etc
if ($LASTEXITCODE -ne 0) { throw 'Reboot the test emulator after its first remount, then retry.' }
$SystemBackupTask = Join-Path $AndroidProjectTask 'backups/android_system_dsp_api36'
New-Item -ItemType Directory -Path $SystemBackupTask -Force | Out-Null
$SystemXmlBackupTask = Join-Path $SystemBackupTask 'audio_effects.xml'
$SystemPolicyBackupTask = Join-Path $SystemBackupTask 'libaudiopolicycomponents.so'
$SystemServerBackupTask = Join-Path $SystemBackupTask 'audioserver'
if (-not (Test-Path -LiteralPath $SystemServerBackupTask)) {
    Invoke-SystemAdb pull /system/bin/audioserver $SystemServerBackupTask
}
if (-not (Test-Path -LiteralPath $SystemPolicyBackupTask)) {
    Invoke-SystemAdb pull /system/lib64/libaudiopolicycomponents.so $SystemPolicyBackupTask
}
if (-not (Test-Path -LiteralPath $SystemXmlBackupTask)) {
    Invoke-SystemAdb pull /vendor/etc/audio_effects.xml $SystemXmlBackupTask
    if ($LASTEXITCODE -ne 0) { throw 'Could not back up the test image configuration.' }
}
if ($Restore) {
    $SystemXmlTask = $SystemXmlBackupTask
    $SystemPolicyTask = $SystemPolicyBackupTask
    $SystemServerTask = $SystemServerBackupTask
} else {
    & (Join-Path $AndroidProjectTask '.venv/Scripts/python.exe') (Join-Path $AndroidProjectTask 'tools/maintenance/system_audio_policy.py')
    if ($LASTEXITCODE -ne 0) { throw 'Unknown system policy; no system files were changed.' }
    & (Join-Path $AndroidProjectTask '.venv/Scripts/python.exe') (Join-Path $AndroidProjectTask 'tools/maintenance/system_audio_suspend.py')
    if ($LASTEXITCODE -ne 0) { throw 'Unknown audioserver; no system files were changed.' }
    $SystemServerTask = Join-Path $AndroidReportTask 'system_dsp/framework/audioserver'
    $SystemPolicyTask = Join-Path $AndroidReportTask 'system_dsp/libaudiopolicycomponents.so'
    $SystemLibraryTask = Join-Path $AndroidReportTask 'system_dsp/x86_64/libcar_dsp_system.so'
    if (-not (Test-Path -LiteralPath $SystemLibraryTask)) { throw 'Run build_system_dsp.ps1 first.' }
    $SystemCurrentXmlTask = Join-Path $AndroidReportTask 'system_dsp/audio_effects_before.xml'
    Invoke-SystemAdb pull /vendor/etc/audio_effects.xml $SystemCurrentXmlTask
    if ($LASTEXITCODE -ne 0) { throw 'Could not read current effect registration.' }
    $SystemXmlTextTask = Get-Content -LiteralPath $SystemCurrentXmlTask -Raw
    if ($SystemXmlTextTask -notmatch '<libraries>' -or $SystemXmlTextTask -notmatch '<effects>') { throw 'Unknown effect configuration layout.' }
    if ($SystemXmlTextTask -notmatch 'name="car_dsp_system"') {
        $SystemXmlTextTask = $SystemXmlTextTask.Replace('</libraries>', '<library name="car_dsp_system" path="libcar_dsp_system.so" /></libraries>')
    }
    if ($SystemXmlTextTask -notmatch '84e6e970-32e5-4e51-9c20-647078373730') {
        $SystemXmlTextTask = $SystemXmlTextTask.Replace('</effects>', '<effect name="car_dsp_shared" library="car_dsp_system" uuid="84e6e970-32e5-4e51-9c20-647078373730" /></effects>')
    }
    $SystemXmlTask = Join-Path $AndroidReportTask 'system_dsp/audio_effects_registered.xml'
    [IO.File]::WriteAllText($SystemXmlTask, $SystemXmlTextTask, (New-Object Text.UTF8Encoding($false)))
}
foreach ($SystemGuardTask in @(
    @{Remote='/system/bin/audioserver'; Original=$SystemServerBackupTask; Patched=(Join-Path $AndroidReportTask 'system_dsp/framework/audioserver')},
    @{Remote='/system/lib64/libaudiopolicycomponents.so'; Original=$SystemPolicyBackupTask; Patched=(Join-Path $AndroidReportTask 'system_dsp/libaudiopolicycomponents.so')}
)) {
    $SystemAllowedTask=@($SystemGuardTask.Original,$SystemGuardTask.Patched) | Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash.ToLowerInvariant() }
    $SystemCurrentHashTask=(& $SystemAdbTask -s $SystemSerialTask shell sha256sum $SystemGuardTask.Remote) -join ''
    if (($SystemCurrentHashTask -split '\s+')[0] -notin $SystemAllowedTask) { throw 'System executable differs from both the original and owned patch; no executable was replaced.' }
}
if ($ValidateOnly) { Write-Output 'Dedicated image fingerprint and executable hashes passed; no system files replaced.'; return }
if (-not $Restore) {
    Invoke-SystemAdb push $SystemLibraryTask /vendor/lib64/soundfx/libcar_dsp_system.so
    & $SystemAdbTask -s $SystemSerialTask shell chmod 644 /vendor/lib64/soundfx/libcar_dsp_system.so
    & $SystemAdbTask -s $SystemSerialTask shell restorecon /vendor/lib64/soundfx/libcar_dsp_system.so
}
Invoke-SystemAdb push $SystemServerTask /system/bin/audioserver
& $SystemAdbTask -s $SystemSerialTask shell chmod 755 /system/bin/audioserver
& $SystemAdbTask -s $SystemSerialTask shell restorecon /system/bin/audioserver
Invoke-SystemAdb push $SystemPolicyTask /system/lib64/libaudiopolicycomponents.so
& $SystemAdbTask -s $SystemSerialTask shell chmod 644 /system/lib64/libaudiopolicycomponents.so
& $SystemAdbTask -s $SystemSerialTask shell restorecon /system/lib64/libaudiopolicycomponents.so
Invoke-SystemAdb push $SystemXmlTask /vendor/etc/audio_effects.xml
if ($LASTEXITCODE -ne 0) { throw 'Could not register the owned effect.' }
& $SystemAdbTask -s $SystemSerialTask shell chmod 644 /vendor/etc/audio_effects.xml
& $SystemAdbTask -s $SystemSerialTask shell restorecon /vendor/etc/audio_effects.xml
& $SystemAdbTask -s $SystemSerialTask reboot
Write-Output 'Dedicated system-DSP emulator is rebooting. Existing Play AVD is unchanged.'
