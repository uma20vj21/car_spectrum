param([switch]$Build, [switch]$Measure,
    [ValidatePattern('^car_dsp_android_[a-zA-Z0-9_]+$')][string]$StageName = 'car_dsp_android_build_20261026')
. (Join-Path $PSScriptRoot 'env.ps1')
$SystemAdbTask = Join-Path $AndroidSdkTask 'platform-tools/adb.exe'
if ('car_dsp_system_api36' -notin @(& $SystemAdbTask -s emulator-5580 emu avd name)) { throw 'Only the dedicated system DSP AVD is permitted.' }
if ($Build) { & (Join-Path $PSScriptRoot 'build_app.ps1') -NativeTests -StageName $StageName }
$SystemStageTask = Join-Path $env:TEMP $StageName
$SystemOwnerTask = Join-Path $SystemStageTask 'car_dsp_owner.txt'
if (-not (Test-Path -LiteralPath $SystemOwnerTask) -or (Get-Content -LiteralPath $SystemOwnerTask -Raw).Trim() -ne $AndroidProjectTask) { throw 'Build the owned fixture stage first with -Build.' }
Copy-Item (Join-Path $AndroidProjectTask 'src/car_dsp_lab/views/spectrum/android/app/src/*') (Join-Path $SystemStageTask 'android/app/src/') -Recurse -Force
$SystemPreferenceTask = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
try {
    # Both APKs are required: AndroidTest alone does not repackage its target APK.
    & (Join-Path $SystemStageTask 'android/gradlew.bat') -p (Join-Path $SystemStageTask 'android') :app:assembleFixture :app:assembleFixtureAndroidTest --no-parallel *> "$AndroidLogTask/system_fixture_build.log"
    $SystemExitTask = $LASTEXITCODE
} finally { $ErrorActionPreference = $SystemPreferenceTask }
if ($SystemExitTask -ne 0) { throw 'Fixture build failed. See logs/system_fixture_build.log.' }
foreach ($SystemApkTask in @('build/app/outputs/apk/fixture/app-fixture.apk','build/app/outputs/apk/androidTest/fixture/app-fixture-androidTest.apk')) {
    & $SystemAdbTask -s emulator-5580 install -r (Join-Path $SystemStageTask $SystemApkTask)
    if ($LASTEXITCODE -ne 0) { throw 'Owned fixture installation failed.' }
}
& $SystemAdbTask -s emulator-5580 shell am force-stop jp.cardsp.lab.app
$SystemOutputTask = @(& $SystemAdbTask -s emulator-5580 shell am instrument -w -e class jp.cardsp.lab.car_spectrum.SystemCoreTest,jp.cardsp.lab.car_spectrum.SystemEngineTest,jp.cardsp.lab.car_spectrum.SystemSuspensionTest jp.cardsp.lab.app.fixture.test/androidx.test.runner.AndroidJUnitRunner)
$SystemOutputTask | Set-Content "$AndroidLogTask/system_dsp_tests.log" -Encoding utf8
if (($SystemOutputTask -join "`n") -notmatch 'OK \(7 tests\)' -or ($SystemOutputTask -join "`n") -match 'FAILURES!!!') { throw 'System DSP tests failed. See logs/system_dsp_tests.log.' }
if ($Measure) {
    & (Join-Path $AndroidProjectTask '.venv/Scripts/python.exe') (Join-Path $AndroidProjectTask 'tools/verification/verify_system_dsp.py')
    if ($LASTEXITCODE -ne 0) { throw 'Post-mix measurement failed.' }
}
Write-Output 'System DSP: shared core, source reset, background controller and foreign EQ coexistence passed.'
