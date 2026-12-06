param([string]$Target = 'android-arm64,android-x64', [switch]$NativeTests, [switch]$DeviceTests,
    [ValidatePattern('^car_dsp_android_[a-zA-Z0-9_]+$')][string]$StageName = 'car_dsp_android_app',
    [ValidateSet('debug','release')][string]$Mode = 'release')
. (Join-Path $PSScriptRoot 'env.ps1')
function Invoke-AndroidCommandTask {
    param([string]$Executable, [string[]]$Arguments, [string]$Log)
    $AndroidPreferenceTask = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Executable @Arguments 2>&1 | Out-File -LiteralPath $Log -Encoding utf8
        $AndroidResultTask = $LASTEXITCODE
    } finally { $ErrorActionPreference = $AndroidPreferenceTask }
    return $AndroidResultTask
}
$AndroidSourceTask = Join-Path $AndroidProjectTask 'src\car_dsp_lab\views\spectrum'
$AndroidBuildTask = [IO.Path]::GetFullPath((Join-Path $env:TEMP $StageName))
$AndroidOwnerTask = Join-Path $AndroidBuildTask 'car_dsp_owner.txt'
if (Test-Path -LiteralPath $AndroidBuildTask) {
    if ((Get-Item -LiteralPath $AndroidBuildTask).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Build staging must be a physical directory.' }
    if (-not (Test-Path -LiteralPath $AndroidOwnerTask) -or (Get-Content -LiteralPath $AndroidOwnerTask -Raw).Trim() -ne $AndroidProjectTask) { throw 'Staging belongs to another project.' }
} else {
    New-Item -ItemType Directory -Path $AndroidBuildTask | Out-Null
    Set-Content -LiteralPath $AndroidOwnerTask -Value $AndroidProjectTask -Encoding utf8
}
& (Join-Path $AndroidProjectTask '.venv\Scripts\python.exe') (Join-Path $AndroidProjectTask 'tools\maintenance\android_catalog.py') *> (Join-Path $AndroidLogTask 'android_catalog.log')
if ($LASTEXITCODE -ne 0) { throw 'Shared model export failed.' }
Get-ChildItem -LiteralPath $AndroidSourceTask -Recurse -File -Force |
    Where-Object { $_.FullName -notmatch '[\\/](build|\.gradle|\.dart_tool|\.idea|ephemeral|\.plugin_symlinks)[\\/]' -and $_.Name -notin @('local.properties','.flutter-plugins-dependencies') } |
    ForEach-Object {
        $AndroidRelativeTask = $_.FullName.Substring($AndroidSourceTask.Length + 1)
        $AndroidDestinationTask = Join-Path $AndroidBuildTask $AndroidRelativeTask
        New-Item -ItemType Directory -Path (Split-Path $AndroidDestinationTask -Parent) -Force | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $AndroidDestinationTask -Force
    }
Push-Location -LiteralPath $AndroidBuildTask
try {
    $AndroidExitTask = Invoke-AndroidCommandTask $AndroidFlutterTask @('pub','get') (Join-Path $AndroidLogTask 'android_app_dependencies.log')
    # Windows plugin metadata can request junctions even during Android setup.
    if ($AndroidExitTask -ne 0 -and (Get-Content (Join-Path $AndroidLogTask 'android_app_dependencies.log') -Raw) -match 'symlink support') {
        & (Join-Path $AndroidProjectTask 'scripts\windows\plugin_links.ps1') -Frontend $AndroidBuildTask
    } elseif ($AndroidExitTask -ne 0) { throw 'Android dependencies failed.' }
    $AndroidExitTask = Invoke-AndroidCommandTask $AndroidFlutterTask @('analyze') (Join-Path $AndroidLogTask 'android_app_analysis.log')
    if ($AndroidExitTask -ne 0) { throw 'Android app analysis failed.' }
    $AndroidExitTask = Invoke-AndroidCommandTask $AndroidFlutterTask @('build','apk',"--$Mode","--target-platform=$Target",'--no-pub') (Join-Path $AndroidLogTask 'android_app_build.log')
    if ($AndroidExitTask -ne 0) { throw 'Android app build failed.' }
    if ($NativeTests) {
        Push-Location android
        try {
            $AndroidExitTask = Invoke-AndroidCommandTask (Join-Path (Get-Location) 'gradlew.bat') @(':app:testFixtureUnitTest') (Join-Path $AndroidLogTask 'android_native_tests.log')
            if ($AndroidExitTask -ne 0) { throw 'Android PCM tests failed.' }
        } finally { Pop-Location }
        $AndroidTestReportTask = Join-Path $AndroidReportTask 'native_tests'
        New-Item -ItemType Directory -Path $AndroidTestReportTask -Force | Out-Null
        Get-ChildItem -LiteralPath 'build\app\test-results\testFixtureUnitTest' -Filter '*.xml' | Copy-Item -Destination $AndroidTestReportTask -Force
    }
    if ($DeviceTests) {
        # A connected phone must not receive fixture tests accidentally.
        $env:ANDROID_SERIAL = 'emulator-5556'
        $AndroidAvdCheckTask = & (Join-Path $AndroidSdkTask 'platform-tools\adb.exe') -s $env:ANDROID_SERIAL emu avd name
        if ($LASTEXITCODE -ne 0 -or 'car_dsp_phone_api36' -notin $AndroidAvdCheckTask) { throw 'Start the CAR DSP LAB test emulator first.' }
        Push-Location android
        try {
            $AndroidExitTask = Invoke-AndroidCommandTask (Join-Path (Get-Location) 'gradlew.bat') @(':app:connectedFixtureAndroidTest') (Join-Path $AndroidLogTask 'android_device_tests.log')
            if ($AndroidExitTask -ne 0) { throw 'Android device tests failed.' }
        } finally { Pop-Location }
        $AndroidDeviceReportTask = Join-Path $AndroidReportTask 'device_tests'
        New-Item -ItemType Directory -Path $AndroidDeviceReportTask -Force | Out-Null
        Get-ChildItem -LiteralPath 'build\app\outputs\androidTest-results\connected' -Filter '*.xml' -Recurse | Copy-Item -Destination $AndroidDeviceReportTask -Force
    }
    $AndroidApkTask = Join-Path $AndroidReportTask 'car_dsp_lab.apk'
    Copy-Item -LiteralPath "build\app\outputs\flutter-apk\app-$Mode.apk" -Destination $AndroidApkTask -Force
    [pscustomobject]@{apk=$AndroidApkTask;target=$Target;package='jp.cardsp.lab.app';mode=$Mode;sha256=(Get-FileHash -LiteralPath $AndroidApkTask -Algorithm SHA256).Hash} |
        ConvertTo-Json | Set-Content (Join-Path $AndroidReportTask 'app_build.json') -Encoding utf8
    Write-Output "Android app APK ready: $AndroidApkTask"
} finally { Pop-Location }
