param([string]$Serial = 'emulator-5556')
. (Join-Path $PSScriptRoot 'env.ps1')
$AndroidInstallPreferenceTask = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
    & (Join-Path $AndroidProjectTask '.venv\Scripts\python.exe') (Join-Path $AndroidProjectTask 'tools\verification\verify_android_app.py') --install --serial $Serial 2>&1 |
        Out-File -LiteralPath (Join-Path $AndroidLogTask 'android_app_install.log') -Encoding utf8
    $AndroidInstallExitTask = $LASTEXITCODE
} finally { $ErrorActionPreference = $AndroidInstallPreferenceTask }
Get-Content -LiteralPath (Join-Path $AndroidLogTask 'android_app_install.log')
if ($AndroidInstallExitTask -ne 0) { throw 'Android app installation failed. See logs/android_app_install.log.' }
