param([switch]$SystemDsp)
. (Join-Path $PSScriptRoot 'env.ps1')
$AudioBridgeSessionTask = Join-Path $AndroidReportTask $(if ($SystemDsp) { 'system_audio_bridge_session.json' } else { 'audio_bridge_session.json' })
if (-not (Test-Path -LiteralPath $AudioBridgeSessionTask)) { return }
$AudioBridgeRecordTask = Get-Content -LiteralPath $AudioBridgeSessionTask -Raw -Encoding utf8 | ConvertFrom-Json
$AudioBridgeExpectedTask = Join-Path $AndroidProjectTask '.venv\Scripts\python.exe'
$AudioBridgeProcessTask = Get-Process -Id $AudioBridgeRecordTask.pid -ErrorAction SilentlyContinue
if ($AudioBridgeProcessTask -and $AudioBridgeProcessTask.Path -eq $AudioBridgeExpectedTask -and
    $AudioBridgeProcessTask.StartTime.ToUniversalTime().Ticks -eq ([datetime]$AudioBridgeRecordTask.started).ToUniversalTime().Ticks) {
    # The Windows venv launcher owns a real Python child; stop only that child
    # when its command line names this project's bridge, then its launcher.
    $AudioBridgeScriptTask = Join-Path $PSScriptRoot 'audio_bridge.py'
    Get-CimInstance Win32_Process -Filter ("ParentProcessId = " + $AudioBridgeProcessTask.Id) |
        Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match [regex]::Escape($AudioBridgeScriptTask) } |
        ForEach-Object { Stop-Process -Id $_.ProcessId }
    if (Get-Process -Id $AudioBridgeProcessTask.Id -ErrorAction SilentlyContinue) { $AudioBridgeProcessTask | Stop-Process }
    Write-Output 'Emulator audio bridge stopped.'
}
