. (Join-Path $PSScriptRoot 'env.ps1')
$CompatProfilesTask = @(
    @{Name='car_dsp_compat_api34'; Package='system-images;android-34;google_apis;x86_64'},
    @{Name='car_dsp_compat_api35_16k'; Package='system-images;android-35;google_apis_ps16k;x86_64'}
)
$CompatListTask = @(& (Join-Path $AndroidSdkTask 'emulator/emulator.exe') -list-avds)
foreach ($CompatProfileTask in $CompatProfilesTask) {
    if ($CompatProfileTask.Name -in $CompatListTask) { continue }
    $CompatPreferenceTask=$ErrorActionPreference; $ErrorActionPreference='Continue'
    try {
        'no' | & (Join-Path $AndroidSdkTask 'cmdline-tools/latest/bin/avdmanager.bat') create avd --name $CompatProfileTask.Name --package $CompatProfileTask.Package --device pixel_7 *> "$AndroidLogTask/compat_create_$($CompatProfileTask.Name).log"
        $CompatExitTask=$LASTEXITCODE
    } finally { $ErrorActionPreference=$CompatPreferenceTask }
    if ($CompatExitTask -ne 0) { throw 'Compatibility AVD creation failed.' }
    $CompatHomeTask=if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android/avd' }
    $CompatConfigTask=Join-Path $CompatHomeTask "$($CompatProfileTask.Name).avd/config.ini"
    $CompatLinesTask=@(Get-Content -LiteralPath $CompatConfigTask)
    foreach ($CompatSettingTask in @{'hw.ramSize'='2048';'hw.cpu.ncore'='2';'hw.lcd.width'='720';'hw.lcd.height'='1600';'hw.lcd.density'='280';'hw.initialOrientation'='landscape';'disk.dataPartition.size'='2G';'hw.camera.back'='none';'hw.camera.front'='none'}.GetEnumerator()) {
        $CompatLinesTask=@($CompatLinesTask | Where-Object { $_ -notmatch ('^'+[regex]::Escape($CompatSettingTask.Key)+'\s*=') })+($CompatSettingTask.Key+'='+$CompatSettingTask.Value)
    }
    [IO.File]::WriteAllLines($CompatConfigTask,$CompatLinesTask,[Text.Encoding]::ASCII)
}
Write-Output 'Owned API 34 and API 35 (16-KiB userspace) compatibility profiles are ready.'
