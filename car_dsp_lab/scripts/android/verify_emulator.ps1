. (Join-Path $PSScriptRoot 'env.ps1')
$AndroidVerifyTask = Join-Path $AndroidProjectTask 'tools\verification\verify_android_env.py'
$AndroidPythonTask = Join-Path $AndroidProjectTask '.venv\Scripts\python.exe'
$AndroidVerifyLogTask = Join-Path $AndroidLogTask 'android_emulator_verify.log'
$AndroidVerifyPreferenceTask = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
    & $AndroidPythonTask $AndroidVerifyTask 2>&1 | Out-File -LiteralPath $AndroidVerifyLogTask -Encoding utf8
    $AndroidVerifyExitTask = $LASTEXITCODE
} finally { $ErrorActionPreference = $AndroidVerifyPreferenceTask }
Get-Content -LiteralPath $AndroidVerifyLogTask
if ($AndroidVerifyExitTask -ne 0) { throw "Android verification failed. See $AndroidVerifyLogTask" }
