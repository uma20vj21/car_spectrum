$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:CAR_DSP_ROOT = $taskRoot
$taskReport = Join-Path $taskRoot 'reports/controls/native_ui.json'
$taskProcess = Start-Process -FilePath (Join-Path $taskRoot 'bin/windows/car_dsp_lab.exe') `
    -ArgumentList '--verify-controls' -WorkingDirectory (Join-Path $taskRoot 'bin/windows') `
    -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $taskRoot 'logs/controls_native_stdout.log') `
    -RedirectStandardError (Join-Path $taskRoot 'logs/controls_native_stderr.log')
if (-not $taskProcess.WaitForExit(60000)) {
    $taskProcess.CloseMainWindow() | Out-Null
    throw 'Windows controls verification timed out.'
}
$taskProcess.Refresh()
$taskResult = Get-Content -LiteralPath $taskReport -Raw | ConvertFrom-Json
$taskResult | Add-Member -NotePropertyName process_exit -NotePropertyValue $taskProcess.ExitCode -Force
$taskResult.passed = $taskResult.passed -and $taskProcess.ExitCode -eq 0
$taskResult | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskReport -Encoding utf8
if (-not $taskResult.passed) { throw "Windows controls verification failed: exit=$($taskProcess.ExitCode)" }
'Windows controls and Apple Music verification passed.'
