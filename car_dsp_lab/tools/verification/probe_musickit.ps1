# Opt-in SDK compatibility probe. No login, token generation or music playback.
param([switch]$Arm64)
. (Join-Path $PSScriptRoot '../../scripts/android/env.ps1')
$KitStageTask = [IO.Path]::GetFullPath((Join-Path $env:TEMP 'car_dsp_android_app'))
if ((Get-Item -LiteralPath $KitStageTask).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Physical staging required.' }
if ((Get-Content -LiteralPath (Join-Path $KitStageTask 'car_dsp_owner.txt') -Raw).Trim() -ne $AndroidProjectTask) { throw 'Stage owner mismatch.' }
$KitAvdTask = & "$AndroidSdkTask/platform-tools/adb.exe" -s emulator-5556 emu avd name
if ('car_dsp_phone_api36' -notin $KitAvdTask) { throw 'Use the owned emulator.' }
$KitBuildTask = Join-Path $KitStageTask 'android/app/build.gradle.kts'
$KitManifestTask = Join-Path $KitStageTask 'android/app/src/fixture/AndroidManifest.xml'
$KitProbeTask = Join-Path $KitStageTask 'android/app/src/androidTest/kotlin/jp/cardsp/lab/car_spectrum/MusicKitProbe.kt'
if (Test-Path -LiteralPath $KitProbeTask) { throw 'A probe is already staged.' }
$KitBuildBytesTask = [IO.File]::ReadAllBytes($KitBuildTask)
$KitManifestBytesTask = [IO.File]::ReadAllBytes($KitManifestTask)
$KitVendorTask = (Join-Path $AndroidProjectTask 'vendor/android_setup/musickit').Replace('\','/')
$KitGradleTask = 'dependencies { add("fixtureImplementation", files("' + $KitVendorTask + '/mediaplayback-release-1.1.1.aar", "' + $KitVendorTask + '/musickitauth-release-1.1.2.aar")); add("fixtureImplementation", "androidx.appcompat:appcompat:1.7.1"); add("fixtureImplementation", "androidx.media:media:1.7.0") }'
$env:ANDROID_SERIAL = 'emulator-5556'
$KitLocationTask = $false
try {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'android/MusicKitProbe.kt') -Destination $KitProbeTask
    Add-Content -LiteralPath $KitBuildTask -Value $KitGradleTask -Encoding utf8
    # The supplied SDK predates Android 12's explicit exported requirement.
    $KitManifestTextTask = [IO.File]::ReadAllText($KitManifestTask).Replace('</application>', '<activity android:name="com.apple.android.sdk.authentication.SDKUriHandlerActivity" android:exported="true" /></application>')
    [IO.File]::WriteAllText($KitManifestTask, $KitManifestTextTask)
    Push-Location (Join-Path $KitStageTask 'android')
    $KitLocationTask = $true
    $KitPreferenceTask = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $KitGradleArgsTask = @(':app:connectedFixtureAndroidTest','-Pandroid.testInstrumentationRunnerArguments.class=jp.cardsp.lab.car_spectrum.MusicKitProbe')
        if ($Arm64) { $KitGradleArgsTask += '-Ptarget-platform=android-arm64' }
        & ./gradlew.bat @KitGradleArgsTask *> "$AndroidLogTask/android_musickit_probe.log"
        $KitExitTask = $LASTEXITCODE
    } finally { $ErrorActionPreference = $KitPreferenceTask }
    if ($KitExitTask -ne 0) { throw 'SDK probe failed. See logs/android_musickit_probe.log.' }
    Get-ChildItem -LiteralPath (Join-Path $KitStageTask 'build/app/outputs/androidTest-results/connected') -Recurse -Filter 'logcat-*MusicKitProbe*.txt' |
        Select-String -Pattern 'MUSICKIT_SDK_PROBE ' | ForEach-Object {
            $KitJsonTask = ($_.Line -split 'MUSICKIT_SDK_PROBE ',2)[1]
            $KitReportNameTask = if ($Arm64) { 'musickit_runtime_probe_arm64.json' } else { 'musickit_runtime_probe.json' }
            $KitJsonTask | Set-Content -LiteralPath (Join-Path $AndroidReportTask $KitReportNameTask) -Encoding utf8
            Write-Output $KitJsonTask
        }
} finally {
    if ($KitLocationTask) { Pop-Location }
    [IO.File]::WriteAllBytes($KitBuildTask,$KitBuildBytesTask)
    [IO.File]::WriteAllBytes($KitManifestTask,$KitManifestBytesTask)
    if (Test-Path -LiteralPath $KitProbeTask) { Remove-Item -LiteralPath $KitProbeTask }
}
