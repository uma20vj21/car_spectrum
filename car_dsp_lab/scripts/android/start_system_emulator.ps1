param([switch]$Headless)
. (Join-Path $PSScriptRoot 'env.ps1')
$SystemSerialTask = 'emulator-5580'
$SystemAdbTask = Join-Path $AndroidSdkTask 'platform-tools/adb.exe'
if (Get-NetTCPConnection -LocalPort 5580,5581,8556 -State Listen -ErrorAction SilentlyContinue) { throw 'Dedicated emulator ports are already in use; no emulator was stopped.' }
$SystemArgumentsTask = @('-avd','car_dsp_system_api36','-port','5580','-writable-system','-no-snapshot','-gpu','host','-memory','3072','-cores','2','-no-boot-anim','-timezone','Asia/Tokyo','-audio','none','-grpc','8556','-grpc-use-token')
if ($Headless) { $SystemArgumentsTask += '-no-window' }
$SystemProcessTask = Start-Process -FilePath (Join-Path $AndroidSdkTask 'emulator/emulator.exe') -ArgumentList $SystemArgumentsTask -WindowStyle Hidden -PassThru -RedirectStandardOutput "$AndroidLogTask/system_emulator_stdout.log" -RedirectStandardError "$AndroidLogTask/system_emulator_stderr.log"
[pscustomobject]@{avd='car_dsp_system_api36';serial=$SystemSerialTask;pid=$SystemProcessTask.Id;headless=$Headless.IsPresent;audio='sdk_grpc_postmix';grpc_port=8556} | ConvertTo-Json | Set-Content "$AndroidReportTask/system_emulator_session.json" -Encoding utf8
if (-not $Headless) {
    Start-Process -FilePath (Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe') -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',('"' + (Join-Path $PSScriptRoot 'ensure_system_runtime.ps1') + '"')) -WindowStyle Hidden -RedirectStandardOutput "$AndroidLogTask/system_runtime_start.log" -RedirectStandardError "$AndroidLogTask/system_runtime_error.log" | Out-Null
    Start-Process -FilePath (Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe') -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',('"' + (Join-Path $PSScriptRoot 'start_audio_bridge.ps1') + '"'),'-SystemDsp','-WaitForBoot','-Wait') -WindowStyle Hidden | Out-Null
}
Write-Output 'Dedicated system DSP AVD starting: emulator-5580.'
