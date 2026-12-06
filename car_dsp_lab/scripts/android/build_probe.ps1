. (Join-Path $PSScriptRoot 'env.ps1')
$AndroidProbeTask = [IO.Path]::GetFullPath((Join-Path $AndroidProjectTask 'tools\android_probe'))
$AndroidProbeBuildTask = [IO.Path]::GetFullPath((Join-Path $env:TEMP 'car_dsp_android_build'))
$AndroidOwnerTask = Join-Path $AndroidProbeBuildTask 'car_dsp_owner.txt'
if (Test-Path -LiteralPath $AndroidProbeBuildTask) {
    if ((Get-Item -LiteralPath $AndroidProbeBuildTask).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Build staging must be a physical directory.' }
    if (-not (Test-Path -LiteralPath $AndroidOwnerTask) -or
        (Get-Content -LiteralPath $AndroidOwnerTask -Raw).Trim() -ne $AndroidProjectTask) { throw 'Build staging belongs to another project.' }
} else {
    New-Item -ItemType Directory -Path $AndroidProbeBuildTask | Out-Null
    Set-Content -LiteralPath $AndroidOwnerTask -Value $AndroidProjectTask -Encoding utf8
}
# Gradle canonicalizes junctions and rejects non-ASCII Windows project paths.
# Copy only regenerable probe sources into a physical ASCII staging directory.
Get-ChildItem -LiteralPath $AndroidProbeTask -Recurse -File -Force |
    Where-Object { $_.FullName -notmatch '[\\/](build|\.gradle|\.dart_tool|\.idea)[\\/]' -and $_.Name -notin @('local.properties','.flutter-plugins-dependencies') } |
    ForEach-Object {
        $AndroidRelativeTask = $_.FullName.Substring($AndroidProbeTask.Length + 1)
        $AndroidDestinationTask = Join-Path $AndroidProbeBuildTask $AndroidRelativeTask
        New-Item -ItemType Directory -Path (Split-Path $AndroidDestinationTask -Parent) -Force | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $AndroidDestinationTask -Force
    }
$AndroidProbePushedTask = $false
try {
    Push-Location -LiteralPath $AndroidProbeBuildTask
    $AndroidProbePushedTask = $true
    & $AndroidFlutterTask pub get *> (Join-Path $AndroidLogTask 'android_probe_dependencies.log')
    if ($LASTEXITCODE -ne 0) { throw 'Probe dependencies failed.' }
    & $AndroidFlutterTask analyze *> (Join-Path $AndroidLogTask 'android_probe_analysis.log')
    if ($LASTEXITCODE -ne 0) { throw 'Probe analysis failed.' }
    & $AndroidFlutterTask build apk --debug --target-platform android-x64 --no-pub *> (Join-Path $AndroidLogTask 'android_probe_build.log')
    if ($LASTEXITCODE -ne 0) { throw 'Android APK build failed.' }
    $AndroidApkTask = Join-Path $AndroidReportTask 'car_dsp_environment_probe.apk'
    Copy-Item -LiteralPath (Join-Path $AndroidProbeBuildTask 'build\app\outputs\flutter-apk\app-debug.apk') -Destination $AndroidApkTask -Force
    [pscustomobject]@{apk=$AndroidApkTask;sha256=(Get-FileHash -LiteralPath $AndroidApkTask -Algorithm SHA256).Hash;
        target='android-x64';purpose='Flutter Android toolchain validation; no radio or DSP implemented'} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $AndroidReportTask 'probe_build.json') -Encoding utf8
    Write-Output "APK built: $AndroidApkTask"
} finally {
    if ($AndroidProbePushedTask) { Pop-Location }
}
