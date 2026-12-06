param()

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The project's Python environment was not found at $python"
}

$reportRoot = Join-Path $projectRoot 'reports\reference_9000\driving_silence'
$report = Join-Path $reportRoot (Get-Date -Format 'yyyyMMdd_HHmmss_fff')
New-Item -ItemType Directory -Path $report -Force | Out-Null
$script:failed = $false

function Invoke-DrivingCheck([string[]]$PythonArgs, [string]$LogName) {
    # Windows PowerShell routes unittest's normal status output through native stderr.
    $ErrorActionPreference = 'Continue'
    & $python -X utf8 -B @PythonArgs 2>&1 |
        ForEach-Object { $_.ToString() } |
        Tee-Object -FilePath (Join-Path $report $LogName)
    if ($LASTEXITCODE -ne 0) { $script:failed = $true }
}

$previousPythonPath = $env:PYTHONPATH
$previousEncoding = [Console]::OutputEncoding
Push-Location -LiteralPath $projectRoot
try {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    if ($previousPythonPath) { $env:PYTHONPATH += [IO.Path]::PathSeparator + $previousPythonPath }
    Write-Host "Driving silence test results: $report"
    Invoke-DrivingCheck -PythonArgs @('-m', 'unittest', 'discover', '-s', 'tests',
        '-p', 'test_dpx9000_driving_silence.py', '-v') -LogName 'tests.log'
    Invoke-DrivingCheck -PythonArgs @('tools/verification/compare_driving_silence.py',
        '--out', $report) -LogName 'comparison.log'
} finally {
    $env:PYTHONPATH = $previousPythonPath
    [Console]::OutputEncoding = $previousEncoding
    Pop-Location
}

Write-Host "Results: $report"
if ($script:failed) {
    Write-Host 'FAIL - See tests.log and comparison.log.' -ForegroundColor Red
    exit 1
}
Write-Host 'PASS - See car_overlay.png and road_hold.png.' -ForegroundColor Green
