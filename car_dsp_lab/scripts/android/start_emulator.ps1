param([switch]$Headless, [switch]$Software, [switch]$ColdBoot, [switch]$FullResolution,
    [ValidateSet('auto','host','swiftshader')][string]$Graphics = 'host',
    [ValidateSet('buffered','default')][string]$Audio = 'buffered')
. (Join-Path $PSScriptRoot 'env.ps1')
Start-Transcript -Path (Join-Path $AndroidLogTask 'android_emulator_start.log') -Force | Out-Null
try {
$AndroidEmulatorTask = Join-Path $AndroidSdkTask 'emulator\emulator.exe'
$AndroidAccelerationTask = @(& $AndroidEmulatorTask -accel-check 2>&1)
$AndroidAccelerationTask | Set-Content -LiteralPath (Join-Path $AndroidLogTask 'android_acceleration.log') -Encoding utf8
if ($LASTEXITCODE -ne 0 -and -not $Software) {
    throw 'Hardware acceleration unavailable. Enable BIOS SVM and Windows Hypervisor Platform, restart, then try again. See docs/ANDROID_SETUP_20261014.md.'
}
if (Get-NetTCPConnection -LocalPort 5556,5557 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Emulator ports 5556/5557 are already in use; no existing emulator was stopped.'
}
& (Join-Path $PSScriptRoot 'configure_emulator.ps1') -FullResolution:$FullResolution
$AndroidGpuTask = if ($Software) { 'swiftshader' } else { $Graphics }
$AndroidEmulatorArgsTask = @('-avd', $AndroidAvdTask, '-port', '5556',
    '-gpu', $AndroidGpuTask, '-memory', '4096', '-cores', '4', '-no-boot-anim', '-timezone', 'Asia/Tokyo')
if ($ColdBoot -or $Headless) { $AndroidEmulatorArgsTask += '-no-snapshot' }
if ($Headless) { $AndroidEmulatorArgsTask += @('-no-window', '-no-audio') }
if ($Software) { $AndroidEmulatorArgsTask += @('-accel', 'off') }
if (-not $Headless -and $Audio -eq 'buffered') {
    if (Get-NetTCPConnection -LocalPort 8554 -State Listen -ErrorAction SilentlyContinue) { throw 'Local emulator audio port 8554 is already in use.' }
    & (Join-Path $AndroidProjectTask '.venv\Scripts\python.exe') -c 'import grpc,grpc_tools,sounddevice' 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Run scripts/android/setup_audio_bridge.ps1 first, or use -Audio default.' }
    $AndroidEmulatorArgsTask += @('-audio', 'none', '-grpc', '8554', '-grpc-use-token')
}
$AndroidEmulatorProcessTask = Start-Process -FilePath $AndroidEmulatorTask -ArgumentList $AndroidEmulatorArgsTask -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $AndroidLogTask 'android_emulator_stdout.log') -RedirectStandardError (Join-Path $AndroidLogTask 'android_emulator_stderr.log')
if (-not $Headless -and $Audio -eq 'buffered') {
    $AndroidAudioLaunchTask = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + (Join-Path $PSScriptRoot 'start_audio_bridge.ps1') + '"'), '-WaitForBoot', '-Wait'
    ) -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $AndroidLogTask 'android_audio_launcher_stdout.log') -RedirectStandardError (Join-Path $AndroidLogTask 'android_audio_launcher_stderr.log')
}
[pscustomobject]@{avd=$AndroidAvdTask;pid=$AndroidEmulatorProcessTask.Id;serial='emulator-5556';software=$Software.IsPresent;headless=$Headless.IsPresent;graphics=$AndroidGpuTask;audio=$Audio;timezone='Asia/Tokyo';cores=4;fullResolution=$FullResolution.IsPresent;coldBoot=($ColdBoot.IsPresent -or $Headless.IsPresent)} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $AndroidReportTask 'emulator_session.json') -Encoding utf8
Write-Output "Emulator starting: $AndroidAvdTask / emulator-5556"
} catch {
    Write-Output ("Emulator start failed: " + $_.Exception.Message)
    throw
} finally { Stop-Transcript | Out-Null }
