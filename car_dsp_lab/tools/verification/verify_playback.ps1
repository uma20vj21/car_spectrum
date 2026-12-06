$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:CAR_DSP_ROOT = $taskRoot
# Initial media playback uses a real UI gesture. After launch, run_windows.vbs
# reveals the existing test window; click the album's Preview button once.
$taskReport = Join-Path $taskRoot 'reports/transport_dolphin/native_playback.json'
$taskProcess = Start-Process -FilePath (Join-Path $taskRoot 'bin/windows/car_dsp_lab.exe') `
    -ArgumentList '--verify-playback' -WorkingDirectory (Join-Path $taskRoot 'bin/windows') `
    -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $taskRoot 'logs/playback_native_stdout.log') `
    -RedirectStandardError (Join-Path $taskRoot 'logs/playback_native_stderr.log')
if (-not $taskProcess.WaitForExit(140000)) {
    $taskProcess.CloseMainWindow() | Out-Null
    throw 'Playback verification timed out.'
}
$taskProcess.Refresh()
$taskResult = Get-Content -LiteralPath $taskReport -Raw | ConvertFrom-Json
$taskResult | Add-Member -NotePropertyName process_exit -NotePropertyValue $taskProcess.ExitCode -Force
$taskResult.passed = $taskResult.passed -and $taskProcess.ExitCode -eq 0
$taskResult | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskReport -Encoding utf8
if (-not $taskResult.passed) { throw "Playback verification failed: exit=$($taskProcess.ExitCode)" }
'Windows playback verification passed.'
