param([string[]]$Abis = @('x86_64','arm64-v8a'),
    [ValidatePattern('^car_dsp_system_[a-zA-Z0-9_]+$')][string]$StageName = 'car_dsp_system_native')
. (Join-Path $PSScriptRoot 'env.ps1')
$SystemStageTask = [IO.Path]::GetFullPath((Join-Path $env:TEMP $StageName))
$SystemOwnerTask = Join-Path $SystemStageTask 'car_dsp_owner.txt'
if (Test-Path -LiteralPath $SystemStageTask) {
    if ((Get-Item -LiteralPath $SystemStageTask).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Physical staging required.' }
    if (-not (Test-Path -LiteralPath $SystemOwnerTask) -or (Get-Content -LiteralPath $SystemOwnerTask -Raw).Trim() -ne $AndroidProjectTask) { throw 'Stage owner mismatch.' }
} else {
    New-Item -ItemType Directory -Path $SystemStageTask | Out-Null
    Set-Content -LiteralPath $SystemOwnerTask -Value $AndroidProjectTask -Encoding utf8
}
$SystemSourceTask = Join-Path $AndroidProjectTask 'src/car_dsp_lab/views/spectrum/android/app/src/main/cpp'
Get-ChildItem -LiteralPath $SystemSourceTask -File | Copy-Item -Destination $SystemStageTask -Force
$SystemNdkTask = Join-Path $AndroidSdkTask 'ndk/28.2.13676358'
$SystemClangTask = Join-Path $SystemNdkTask 'toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
foreach ($SystemAbiTask in $Abis) {
    if ($SystemAbiTask -notin @('x86_64','arm64-v8a')) { throw 'Unsupported ABI.' }
    $SystemBuildTask = Join-Path $SystemStageTask $SystemAbiTask
    $SystemLogTask = Join-Path $AndroidLogTask "system_dsp_build_$SystemAbiTask.log"
    $SystemPreferenceTask = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        New-Item -ItemType Directory -Path $SystemBuildTask -Force | Out-Null
        $SystemTripleTask = if ($SystemAbiTask -eq 'x86_64') { 'x86_64-linux-android28' } else { 'aarch64-linux-android28' }
        & $SystemClangTask "--target=$SystemTripleTask" -shared -fPIC -std=c++17 -O2 -static-libstdc++ -ffp-contract=off -fvisibility=hidden -Wall -Wextra -Werror '-Wl,--no-undefined' '-Wl,-z,max-page-size=16384' (Join-Path $SystemStageTask 'system_effect.cpp') -o (Join-Path $SystemBuildTask 'libcar_dsp_system.so') *> $SystemLogTask
        $SystemResultTask = $LASTEXITCODE
    } finally { $ErrorActionPreference = $SystemPreferenceTask }
    if ($SystemResultTask -ne 0) { Get-Content -LiteralPath $SystemLogTask -Tail 25; throw "System DSP build failed: $SystemAbiTask" }
    $SystemOutputTask = Join-Path $AndroidReportTask "system_dsp/$SystemAbiTask"
    New-Item -ItemType Directory -Path $SystemOutputTask -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $SystemBuildTask 'libcar_dsp_system.so') -Destination $SystemOutputTask -Force
    Write-Output "System DSP built: $SystemAbiTask"
}
