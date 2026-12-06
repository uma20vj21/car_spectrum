$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskLogs = Join-Path $taskRoot 'logs'
New-Item -ItemType Directory -Path $taskLogs -Force | Out-Null
$startupLog = Join-Path $taskLogs 'startup.log'
Set-Content -LiteralPath $startupLog -Value ("{0:yyyy-MM-dd HH:mm:ss} Starting CAR DSP LAB" -f (Get-Date)) -Encoding utf8
try {
    $app = Join-Path $taskRoot 'bin\windows\car_dsp_lab.exe'
    if (-not (Test-Path -LiteralPath $app)) { throw 'Windows application is missing. Run scripts/windows/build_windows.ps1 first.' }
    $env:CAR_DSP_ROOT = $taskRoot
    Start-Process -FilePath $app -WorkingDirectory (Split-Path $app) -RedirectStandardOutput (Join-Path $taskLogs 'native_stdout.log') -RedirectStandardError (Join-Path $taskLogs 'native_stderr.log')
    Add-Content -LiteralPath $startupLog -Value 'Native UI launched. Audio backend starts asynchronously.' -Encoding utf8
} catch {
    $_ | Out-String | Add-Content -LiteralPath $startupLog -Encoding utf8
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show("Could not start CAR DSP LAB. See logs/startup.log.`n$($_.Exception.Message)", 'CAR DSP LAB') | Out-Null
    exit 1
}
