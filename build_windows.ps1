param([string]$Flutter, [switch]$SkipTests, [switch]$FrontendOnly)

$ErrorActionPreference = 'Stop'
$buildScript = Join-Path $PSScriptRoot 'car_dsp_lab\scripts\windows\build_windows.ps1'
& $buildScript @PSBoundParameters
