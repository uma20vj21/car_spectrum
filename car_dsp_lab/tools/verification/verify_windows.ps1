param([ValidateSet('dpx770','dpx770_polish','independent_audio')][string]$Report = 'dpx770')
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskExe = Join-Path $taskRoot 'bin\windows\car_dsp_lab.exe'
$taskReport = Join-Path $taskRoot "reports\$Report\desktop.json"
New-Item -ItemType Directory -Path (Split-Path $taskReport -Parent) -Force | Out-Null
$taskApp = $null
$taskResult = @{}
function Get-TaskApp {
    @(Get-Process -Name car_dsp_lab -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $taskExe })
}
if ((Get-TaskApp).Count) { throw 'Close this project app before running its startup test.' }
$taskClock = [Diagnostics.Stopwatch]::StartNew()
try {
    & wscript.exe (Join-Path $taskRoot 'run_windows.vbs')
    do {
        Start-Sleep -Milliseconds 100
        $taskApp = Get-TaskApp | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    } while (-not $taskApp -and $taskClock.Elapsed.TotalSeconds -lt 12)
    if (-not $taskApp) { throw 'Normal startup did not create a visible window.' }
    $taskResult.window_seconds = $taskClock.Elapsed.TotalSeconds
    $taskResult.title = $taskApp.MainWindowTitle
    if ($taskResult.title -notlike '*DPX-770MD') { throw 'Wrong application title.' }
    Start-Sleep -Milliseconds 1800
    $taskChildren = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($taskApp.Id)")
    $taskResult.backend_count = @($taskChildren | Where-Object { $_.CommandLine -like '*car_dsp_lab*--backend*' }).Count
    if ($taskResult.backend_count -ne 1) { throw 'Native app must own exactly one backend.' }
    & wscript.exe (Join-Path $taskRoot 'run_windows.vbs')
    Start-Sleep -Milliseconds 800
    $taskResult.single_instance_count = (Get-TaskApp).Count
    if ($taskResult.single_instance_count -ne 1) { throw 'Duplicate app process remained.' }
} finally {
    if ($taskApp -and -not $taskApp.HasExited) {
        $taskApp.CloseMainWindow() | Out-Null
        $taskResult.closed = $taskApp.WaitForExit(6000)
    }
    Start-Sleep -Milliseconds 700
    $taskResult.remaining_backend_processes = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -like "*$taskRoot*car_dsp_lab*--backend*" }).Count
    $taskResult.remaining_media_processes = @(Get-Process -Name media_watch -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq (Join-Path $taskRoot 'bin\windows\media_watch.exe') }).Count
    $taskResult | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $taskReport -Encoding utf8
}
if (-not $taskResult.closed -or $taskResult.remaining_backend_processes -or $taskResult.remaining_media_processes) {
    throw 'App shutdown left a child process.'
}
$taskResult | ConvertTo-Json -Depth 4

