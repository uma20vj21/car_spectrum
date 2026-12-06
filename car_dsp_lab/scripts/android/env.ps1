$ErrorActionPreference = 'Stop'
$AndroidProjectTask = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$AndroidSdkTask = [Environment]::GetEnvironmentVariable('ANDROID_HOME', 'User')
if (-not $AndroidSdkTask) { $AndroidSdkTask = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$AndroidSdkTask = [IO.Path]::GetFullPath($AndroidSdkTask)
$AndroidJavaTask = 'C:\Program Files\Android\Android Studio\jbr'
$AndroidFlutterTask = 'C:\src\flutter\bin\flutter.bat'
if (-not (Test-Path -LiteralPath (Join-Path $AndroidJavaTask 'bin\java.exe'))) {
    throw 'Android Studio bundled JDK was not found.'
}
$env:ANDROID_HOME = $AndroidSdkTask
$env:JAVA_HOME = $AndroidJavaTask
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
foreach ($AndroidProcessPathTask in @('C:\src\flutter\bin',
    (Join-Path $AndroidSdkTask 'platform-tools'), (Join-Path $AndroidSdkTask 'emulator'),
    (Join-Path $AndroidSdkTask 'cmdline-tools\latest\bin'))) {
    if ($AndroidProcessPathTask -notin @($env:Path -split ';')) {
        $env:Path += ';' + $AndroidProcessPathTask
    }
}
$AndroidLogTask = Join-Path $AndroidProjectTask 'logs'
$AndroidReportTask = Join-Path $AndroidProjectTask 'reports\android'
$AndroidAvdTask = 'car_dsp_phone_api36'
New-Item -ItemType Directory -Path $AndroidLogTask, $AndroidReportTask -Force | Out-Null
