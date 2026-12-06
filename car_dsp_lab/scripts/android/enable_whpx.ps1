#Requires -RunAsAdministrator
# Run manually after review. Enables only WHPX; never restarts the PC.
$ErrorActionPreference = 'Stop'
$AndroidFeatureRootTask = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Start-Transcript -Path (Join-Path $AndroidFeatureRootTask 'logs\android_whpx_enable.log') -Append
try {
    $AndroidFeatureTask = Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart
    $AndroidFeatureTask | Format-List FeatureName, State, RestartNeeded
    if (-not (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled) {
        Write-Output 'BIOS/UEFI: enable AMD SVM before the next boot.'
    }
    Write-Output 'Restart manually when convenient, then run scripts/android/start_emulator.ps1.'
} finally { Stop-Transcript }
