. (Join-Path $PSScriptRoot 'env.ps1')
$RuntimeAdbTask=Join-Path $AndroidSdkTask 'platform-tools/adb.exe'
function Wait-SystemBootTask {
    & $RuntimeAdbTask -s emulator-5580 wait-for-device
    $RuntimeDeadlineTask=(Get-Date).AddMinutes(3)
    do {
        if ((& $RuntimeAdbTask -s emulator-5580 shell getprop sys.boot_completed) -eq '1') { return }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $RuntimeDeadlineTask)
    throw 'Dedicated common DSP AVD boot timed out.'
}
Wait-SystemBootTask
if ('car_dsp_system_api36' -notin @(& $RuntimeAdbTask -s emulator-5580 emu avd name)) { throw 'Dedicated AVD mismatch.' }
if ((& $RuntimeAdbTask -s emulator-5580 shell getprop ro.build.type).Trim() -ne 'userdebug') { throw 'Dedicated userdebug image required.' }
$RuntimePreferenceTask=$ErrorActionPreference; $ErrorActionPreference='Continue'
try { & $RuntimeAdbTask -s emulator-5580 root; $RuntimeRootExitTask=$LASTEXITCODE }
finally { $ErrorActionPreference=$RuntimePreferenceTask }
if ($RuntimeRootExitTask -ne 0) { throw 'Dedicated AVD root failed.' }
& $RuntimeAdbTask -s emulator-5580 wait-for-device
$RuntimeFilesTask=@{
    '/system/bin/audioserver'='system_dsp/framework/audioserver'
    '/system/lib64/libaudiopolicycomponents.so'='system_dsp/libaudiopolicycomponents.so'
    '/vendor/lib64/soundfx/libcar_dsp_system.so'='system_dsp/x86_64/libcar_dsp_system.so'
}
$RuntimeUpdateTask=$false
foreach ($RuntimeFileTask in $RuntimeFilesTask.GetEnumerator()) {
    $RuntimeLocalTask=Join-Path $AndroidReportTask $RuntimeFileTask.Value
    if (-not (Test-Path -LiteralPath $RuntimeLocalTask)) { throw "Missing built system DSP artifact: $RuntimeLocalTask" }
    $RuntimeExpectedTask=(Get-FileHash -LiteralPath $RuntimeLocalTask -Algorithm SHA256).Hash.ToLowerInvariant()
    $RuntimePreferenceTask=$ErrorActionPreference; $ErrorActionPreference='Continue'
    try { $RuntimeActualTask=(& $RuntimeAdbTask -s emulator-5580 shell sha256sum $RuntimeFileTask.Key 2>$null) -join '' }
    finally { $ErrorActionPreference=$RuntimePreferenceTask }
    if ($RuntimeActualTask -notlike "$RuntimeExpectedTask *") { $RuntimeUpdateTask=$true }
}
if ($RuntimeUpdateTask) {
    & (Join-Path $PSScriptRoot 'install_system_dsp.ps1')
    Start-Sleep -Seconds 3
    Wait-SystemBootTask
}
& (Join-Path $PSScriptRoot 'install_app.ps1') -Serial emulator-5580
Write-Output 'Common DSP runtime and app ready on emulator-5580.'
