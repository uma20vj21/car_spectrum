param(
    [ValidateRange(-12, 30)][int]$GainDb = 14,
    [ValidateRange(1, 5)][int]$Response = 4,
    [string]$Screenshot
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The project's Python environment was not found at $python"
}
if ($Screenshot) {
    $Screenshot = (Resolve-Path -LiteralPath $Screenshot).Path
}
$reportRoot = Join-Path $projectRoot 'reports\reference_9000\spiders_net_hardware_motion'
$report = Join-Path $reportRoot (Get-Date -Format 'yyyyMMdd_HHmmss_fff')
New-Item -ItemType Directory -Path $report -Force | Out-Null
$script:failed = $false

function Invoke-LoggedPython([string[]]$PythonArgs, [string]$LogName) {
    # Windows PowerShell represents native stderr from unittest as ErrorRecords.
    $ErrorActionPreference = 'Continue'
    & $python -X utf8 -B @PythonArgs 2>&1 |
        ForEach-Object { $_.ToString() } |
        Tee-Object -FilePath (Join-Path $report $LogName)
    if ($LASTEXITCODE -ne 0) { $script:failed = $true }
}

$savedPath = $env:PYTHONPATH
$savedConsoleEncoding = [Console]::OutputEncoding
Push-Location -LiteralPath $projectRoot
try {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    if ($savedPath) { $env:PYTHONPATH += [IO.Path]::PathSeparator + $savedPath }
    Write-Host "Results: $report"
    Invoke-LoggedPython -PythonArgs @('-m', 'unittest', 'discover', '-s', 'tests',
        '-p', 'test_dpx9000_spiders_net.py', '-v') -LogName 'spiders_net.log'
    Invoke-LoggedPython -PythonArgs @('-m', 'unittest', 'discover', '-s', 'tests',
        '-p', 'test_spectrum_motion_repair.py', '-v') -LogName 'spectrum_motion.log'

    $compare = @('tools/verification/compare_spiders_net_hardware.py',
        '--out', $report, '--gain', "$GainDb", '--speed', "$Response")
    if ($Screenshot) { $compare += @('--screenshot', $Screenshot) }
    Invoke-LoggedPython -PythonArgs $compare -LogName 'comparison.log'
} finally {
    $env:PYTHONPATH = $savedPath
    [Console]::OutputEncoding = $savedConsoleEncoding
    Pop-Location
}

Write-Host "Results: $report"
if ($script:failed) { exit 1 }
exit 0
