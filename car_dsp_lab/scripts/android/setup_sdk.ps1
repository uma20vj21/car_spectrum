# Reuses Android Studio's existing SDK. Only downloads official Google packages.
. (Join-Path $PSScriptRoot 'env.ps1')
$AndroidStageTask = Join-Path $AndroidProjectTask 'vendor\android_setup'
New-Item -ItemType Directory -Path $AndroidStageTask -Force | Out-Null
$AndroidBackupTask = Join-Path $AndroidProjectTask 'backups\android_environment_before_20261014.json'
if (-not (Test-Path -LiteralPath $AndroidBackupTask)) {
    $AndroidBeforeTask = @{}
    foreach ($AndroidNameTask in @('ANDROID_HOME', 'JAVA_HOME', 'Path')) {
        $AndroidBeforeTask[$AndroidNameTask] = [Environment]::GetEnvironmentVariable($AndroidNameTask, 'User')
    }
    $AndroidBeforeTask | ConvertTo-Json | Set-Content -LiteralPath $AndroidBackupTask -Encoding utf8
}
$AndroidCmdTask = Join-Path $AndroidSdkTask 'cmdline-tools\latest'
if (-not (Test-Path -LiteralPath (Join-Path $AndroidCmdTask 'bin\sdkmanager.bat'))) {
    $AndroidRepoFileTask = Join-Path $AndroidStageTask 'repository2-3.xml'
    Invoke-WebRequest -Uri 'https://dl.google.com/android/repository/repository2-3.xml' -OutFile $AndroidRepoFileTask
    [xml]$AndroidRepoTask = Get-Content -LiteralPath $AndroidRepoFileTask -Raw
    $AndroidPackageTask = $AndroidRepoTask.SelectSingleNode('//*[local-name()="remotePackage" and @path="cmdline-tools;latest"]')
    $AndroidArchiveTask = @($AndroidPackageTask.SelectNodes('.//*[local-name()="archive"]')) |
        Where-Object { $_.SelectSingleNode('./*[local-name()="host-os"]').InnerText -eq 'windows' } |
        Select-Object -First 1
    $AndroidArchiveNameTask = $AndroidArchiveTask.SelectSingleNode('.//*[local-name()="url"]').InnerText
    $AndroidExpectedTask = $AndroidArchiveTask.SelectSingleNode('.//*[local-name()="checksum"]').InnerText
    if ($AndroidArchiveNameTask -notmatch '^commandlinetools-win-[0-9]+_latest\.zip$') {
        throw 'Unexpected Google package archive name.'
    }
    $AndroidZipTask = Join-Path $AndroidStageTask $AndroidArchiveNameTask
    Invoke-WebRequest -Uri ("https://dl.google.com/android/repository/" + $AndroidArchiveNameTask) -OutFile $AndroidZipTask
    if ((Get-FileHash -LiteralPath $AndroidZipTask -Algorithm SHA1).Hash.ToLowerInvariant() -ne $AndroidExpectedTask) {
        throw 'Google command-line package checksum mismatch.'
    }
    $AndroidExtractTask = Join-Path $AndroidStageTask 'commandline_extract'
    [IO.Compression.ZipFile]::ExtractToDirectory($AndroidZipTask, $AndroidExtractTask)
    New-Item -ItemType Directory -Path $AndroidCmdTask -Force | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $AndroidExtractTask 'cmdline-tools') -Force |
        Copy-Item -Destination $AndroidCmdTask -Recurse -Force
    [pscustomobject]@{url="https://dl.google.com/android/repository/$AndroidArchiveNameTask";sha1=$AndroidExpectedTask;
        sha256=(Get-FileHash -LiteralPath $AndroidZipTask -Algorithm SHA256).Hash;installed=$AndroidCmdTask} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $AndroidReportTask 'commandline_package.json') -Encoding utf8
}
# Current Android CLI manages SDK terms during package setup. The legacy
# sdkmanager --licenses switch is no longer required in command-line tools 23.
$AndroidPackagesTask = @('platforms/android-36', 'build-tools/36.0.0', 'platform-tools',
    'system-images/android-36/google_apis_playstore/x86_64')
$AndroidCliTask = Join-Path $AndroidCmdTask 'bin\android.exe'
foreach ($AndroidInstallTask in $AndroidPackagesTask) {
    & $AndroidCliTask --no-metrics "--sdk=$AndroidSdkTask" sdk install $AndroidInstallTask *>> (Join-Path $AndroidLogTask 'android_sdk_install.log')
    if ($LASTEXITCODE -ne 0) { throw "Android SDK package installation failed: $AndroidInstallTask" }
}
$AndroidAvdManagerTask = Join-Path $AndroidCmdTask 'bin\avdmanager.bat'
& $AndroidAvdManagerTask list device *> (Join-Path $AndroidLogTask 'android_devices.log')
if ($LASTEXITCODE -ne 0) { throw 'Android device profile lookup failed.' }
$AndroidProfilesTask = Get-Content -LiteralPath (Join-Path $AndroidLogTask 'android_devices.log') -Raw
$AndroidDeviceTask = if ($AndroidProfilesTask -match '"pixel_7"') { 'pixel_7' }
    elseif ($AndroidProfilesTask -match '"pixel"') { 'pixel' } else { throw 'No supported Pixel profile found.' }
$AndroidExistingTask = @(& (Join-Path $AndroidSdkTask 'emulator\emulator.exe') -list-avds)
if ($AndroidAvdTask -notin $AndroidExistingTask) {
    $AndroidImageTask = $AndroidPackagesTask[-1].Replace('/', ';')
    'no' | & $AndroidAvdManagerTask create avd --name $AndroidAvdTask --package $AndroidImageTask --device $AndroidDeviceTask *> (Join-Path $AndroidLogTask 'android_avd_create.log')
    if ($LASTEXITCODE -ne 0) { throw 'Android virtual device creation failed.' }
}
$AndroidAvdRootTask = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android\avd' }
$AndroidConfigTask = Join-Path $AndroidAvdRootTask "$AndroidAvdTask.avd\config.ini"
$AndroidLinesTask = @(Get-Content -LiteralPath $AndroidConfigTask)
foreach ($AndroidSettingTask in @{'hw.ramSize'='4096';'hw.initialOrientation'='landscape';'hw.gpu.enabled'='yes';'hw.gpu.mode'='auto'}.GetEnumerator()) {
    $AndroidPatternTask = '^' + [regex]::Escape($AndroidSettingTask.Key) + '\s*='
    $AndroidLinesTask = @($AndroidLinesTask | Where-Object { $_ -notmatch $AndroidPatternTask }) +
        ($AndroidSettingTask.Key + '=' + $AndroidSettingTask.Value)
}
$AndroidLinesTask | Set-Content -LiteralPath $AndroidConfigTask -Encoding ascii
[Environment]::SetEnvironmentVariable('ANDROID_HOME', $AndroidSdkTask, 'User')
[Environment]::SetEnvironmentVariable('JAVA_HOME', $AndroidJavaTask, 'User')
$AndroidUserPathTask = [Environment]::GetEnvironmentVariable('Path', 'User')
$AndroidEntriesTask = @($AndroidUserPathTask -split ';' | Where-Object { $_ })
foreach ($AndroidEntryTask in @('C:\src\flutter\bin', (Join-Path $AndroidSdkTask 'platform-tools'),
    (Join-Path $AndroidSdkTask 'emulator'), (Join-Path $AndroidCmdTask 'bin'))) {
    if ($AndroidEntryTask -notin $AndroidEntriesTask) { $AndroidEntriesTask += $AndroidEntryTask }
}
[Environment]::SetEnvironmentVariable('Path', ($AndroidEntriesTask -join ';'), 'User')
& $AndroidFlutterTask config --android-sdk $AndroidSdkTask --jdk-dir $AndroidJavaTask *> (Join-Path $AndroidLogTask 'android_flutter_config.log')
if ($LASTEXITCODE -ne 0) { throw 'Flutter Android configuration failed.' }
& $AndroidFlutterTask doctor -v *> (Join-Path $AndroidLogTask 'android_doctor_setup.log')
Write-Output "SDK and AVD ready: $AndroidAvdTask"
