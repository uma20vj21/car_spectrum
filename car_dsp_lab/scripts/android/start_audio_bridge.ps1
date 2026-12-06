param([switch]$WaitForBoot, [switch]$Wait, [switch]$SystemDsp)
. (Join-Path $PSScriptRoot 'env.ps1')
$AudioBridgePythonTask = Join-Path $AndroidProjectTask '.venv\Scripts\python.exe'
$AudioBridgeScriptTask = Join-Path $PSScriptRoot 'audio_bridge.py'
$AudioBridgePrefixTask = if ($SystemDsp) { 'system_audio_bridge' } else { 'audio_bridge' }
$AudioBridgeSerialTask = if ($SystemDsp) { 'emulator-5580' } else { 'emulator-5556' }
$AudioBridgeAvdNameTask = if ($SystemDsp) { 'car_dsp_system_api36' } else { 'car_dsp_phone_api36' }
$AudioBridgeSessionTask = Join-Path $AndroidReportTask ($AudioBridgePrefixTask + '_session.json')
$AudioBridgeAdbTask = Join-Path $AndroidSdkTask 'platform-tools\adb.exe'
if ($WaitForBoot) {
    $AudioBridgeDeadlineTask = (Get-Date).AddSeconds(150)
    do {
        $AudioBridgePreferenceTask = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue' # adb is expected to be unavailable during cold boot.
            $AudioBridgeBootTask = & $AudioBridgeAdbTask -s $AudioBridgeSerialTask shell getprop sys.boot_completed 2>$null
        } finally { $ErrorActionPreference = $AudioBridgePreferenceTask }
        if ($AudioBridgeBootTask -eq '1') { break }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $AudioBridgeDeadlineTask)
    if ($AudioBridgeBootTask -ne '1') { throw 'The emulator did not finish booting.' }
}
$AudioBridgeAvdTask = & $AudioBridgeAdbTask -s $AudioBridgeSerialTask emu avd name
if ($LASTEXITCODE -ne 0 -or $AudioBridgeAvdNameTask -notin $AudioBridgeAvdTask) { throw 'Use only the matching CAR DSP LAB emulator.' }
if (Test-Path -LiteralPath $AudioBridgeSessionTask) {
    $AudioBridgePreviousTask = Get-Content -LiteralPath $AudioBridgeSessionTask -Raw -Encoding utf8 | ConvertFrom-Json
    $AudioBridgeRunningTask = Get-Process -Id $AudioBridgePreviousTask.pid -ErrorAction SilentlyContinue
    if ($AudioBridgeRunningTask -and $AudioBridgeRunningTask.Path -eq $AudioBridgePythonTask -and
        $AudioBridgeRunningTask.StartTime.ToUniversalTime().Ticks -eq ([datetime]$AudioBridgePreviousTask.started).ToUniversalTime().Ticks) {
        Write-Output 'Emulator audio bridge is already running.'
        if ($Wait) { $AudioBridgeRunningTask | Wait-Process }
        return
    }
}
$AudioBridgeArgsTask = @(
    '-u', ('"' + $AudioBridgeScriptTask + '"')
)
if ($SystemDsp) { $AudioBridgeArgsTask += '--system-dsp' }
$AudioBridgeProcessTask = Start-Process -FilePath $AudioBridgePythonTask -ArgumentList $AudioBridgeArgsTask -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $AndroidLogTask ($AudioBridgePrefixTask + '_stdout.log')) -RedirectStandardError (Join-Path $AndroidLogTask ($AudioBridgePrefixTask + '_stderr.log'))
[pscustomobject]@{pid=$AudioBridgeProcessTask.Id;started=$AudioBridgeProcessTask.StartTime.ToUniversalTime().ToString('o');
    executable=$AudioBridgePythonTask;serial=$AudioBridgeSerialTask;transport='sdk_grpc_postmix';buffer_ms=400} |
    ConvertTo-Json | Set-Content -LiteralPath $AudioBridgeSessionTask -Encoding utf8
Write-Output 'Emulator audio bridge: SDK post-mix PCM / 400 ms buffer / no recording.'
if ($AudioBridgeProcessTask.WaitForExit(1500)) { throw 'Audio bridge could not start. See logs/android_audio_bridge_stderr.log.' }
if ($Wait) { $AudioBridgeProcessTask | Wait-Process }
