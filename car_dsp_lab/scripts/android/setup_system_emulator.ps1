. (Join-Path $PSScriptRoot 'env.ps1')
$SystemAvdTask = 'car_dsp_system_api36'
$SystemImageTask = Join-Path $AndroidSdkTask 'system-images/android-36/google_apis/x86_64'
if (-not (Test-Path -LiteralPath "$SystemImageTask/system.img")) {
    throw 'Install Android 36 Google APIs x86_64 revision 7 in SDK Manager first. The owned policy patch rejects other revisions.'
}
$SystemPackagesTask = Get-Content -LiteralPath "$SystemImageTask/source.properties" -Raw
if ($SystemPackagesTask -notmatch '(?m)^Pkg.Revision\s*=\s*7\s*$') { throw 'This setup currently supports image revision 7 only.' }
$SystemAvdsTask = @(& (Join-Path $AndroidSdkTask 'emulator/emulator.exe') -list-avds)
if ($SystemAvdTask -notin $SystemAvdsTask) {
    $SystemNativePreferenceTask = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try {
        'no' | & (Join-Path $AndroidSdkTask 'cmdline-tools/latest/bin/avdmanager.bat') create avd --name $SystemAvdTask --package 'system-images;android-36;google_apis;x86_64' --device pixel_7 *> "$AndroidLogTask/system_avd_create.log"
        $SystemNativeExitTask = $LASTEXITCODE
    } finally { $ErrorActionPreference = $SystemNativePreferenceTask }
    if ($SystemNativeExitTask -ne 0) { throw 'Dedicated AVD creation failed. See logs/system_avd_create.log.' }
}
if (Get-NetTCPConnection -LocalPort 5580,5581 -State Listen -ErrorAction SilentlyContinue) { throw 'Close the dedicated AVD before changing its profile.' }
$SystemAvdHomeTask = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android/avd' }
$SystemConfigTask = Join-Path $SystemAvdHomeTask "$SystemAvdTask.avd/config.ini"
$SystemLinesTask = @(Get-Content -LiteralPath $SystemConfigTask)
foreach ($SystemSettingTask in @{'hw.ramSize'='3072';'hw.cpu.ncore'='2';'hw.lcd.width'='720';'hw.lcd.height'='1600';'hw.lcd.density'='280';'hw.initialOrientation'='landscape';'hw.gpu.enabled'='yes';'hw.gpu.mode'='host';'hw.audioInput'='no';'hw.audioOutput'='yes';'hw.camera.back'='none';'hw.camera.front'='none'}.GetEnumerator()) {
    $SystemLinesTask = @($SystemLinesTask | Where-Object { $_ -notmatch ('^' + [regex]::Escape($SystemSettingTask.Key) + '\s*=') }) + ($SystemSettingTask.Key + '=' + $SystemSettingTask.Value)
}
[IO.File]::WriteAllLines($SystemConfigTask,$SystemLinesTask,[Text.Encoding]::ASCII)
Write-Output 'Dedicated userdebug AVD ready. Existing Google Play AVD is unchanged.'
