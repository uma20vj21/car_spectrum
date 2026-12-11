param([string]$Flutter = 'C:\src\flutter\bin\flutter.bat', [switch]$SkipTests, [switch]$FrontendOnly)
$ErrorActionPreference = 'Stop'
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskLogs = Join-Path $taskRoot 'logs'
New-Item -ItemType Directory -Path $taskLogs -Force | Out-Null
$taskLog = Join-Path $taskLogs 'windows_build.log'
$frontend = Join-Path $taskRoot 'src\car_dsp_lab\views\spectrum'
# Flutter's analyzer protocol counts multibyte paths incorrectly on this SDK.
$taskLink = Join-Path $env:TEMP 'car_dsp_lab_frontend'
if (Test-Path -LiteralPath $taskLink) {
    $linkItem = Get-Item -LiteralPath $taskLink
    if (-not ($linkItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $linkItem.Target -ne $frontend) { throw "Build link already belongs to another path: $taskLink" }
} else {
    New-Item -ItemType Junction -Path $taskLink -Target $frontend | Out-Null
}
Set-Content -LiteralPath $taskLog -Value "Windows build $(Get-Date -Format o)" -Encoding utf8
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$taskPushed = $false

function Invoke-FlutterBuildStep([string[]]$BuildArguments, [string]$FailureMessage) {
    # Flutter and CMake can report informational output to stderr. Windows
    # PowerShell 5 treats that as an error under Stop, so use the exit code.
    $ErrorActionPreference = 'Continue'
    & $Flutter @BuildArguments *>> $taskLog
    if ($LASTEXITCODE -ne 0) { throw "$FailureMessage See logs/windows_build.log." }
}

try {
    if (-not $FrontendOnly) {
        & (Join-Path $PSScriptRoot 'build_audio.ps1')
        & (Join-Path $PSScriptRoot 'build_media.ps1')
    }
    # VS developer shell refreshes the process environment. Set this afterwards
    # so Flutter's verification artifacts always land in the project reports/.
    $env:CAR_DSP_ROOT = $taskRoot
    Push-Location -LiteralPath $taskLink
    $taskPushed = $true
    & $Flutter pub get *>> $taskLog
    if ($LASTEXITCODE -ne 0 -and (Test-Path -LiteralPath '.flutter-plugins-dependencies') -and
        (Get-Content -LiteralPath $taskLog -Tail 20) -match 'requires symlink support') {
        & (Join-Path $PSScriptRoot 'plugin_links.ps1') -Frontend $frontend
        & $Flutter pub get *>> $taskLog
    }
    if ($LASTEXITCODE -ne 0) { throw 'Flutter dependency resolution failed.' }
    # pub get can succeed with cached metadata while native plugin links are
    # still missing. Prepare junctions before the Windows build as well.
    & (Join-Path $PSScriptRoot 'plugin_links.ps1') -Frontend $frontend
    # Log informational SDK deprecations and keep warnings and errors fatal.
    Invoke-FlutterBuildStep -BuildArguments @('analyze', '--no-pub', '--no-fatal-infos') -FailureMessage 'Flutter analysis failed.'
    if (-not $SkipTests) {
        $env:CAR_DSP_REPORT_DIR = Join-Path $taskRoot ('reports\tests\build_' + (Get-Date -Format 'yyyyMMdd_HHmmss_fff'))
        foreach ($taskReportFolder in @('controls','dpx770_polish','ui_revision','radio_text')) {
            New-Item -ItemType Directory -Path (Join-Path $env:CAR_DSP_REPORT_DIR $taskReportFolder) -Force | Out-Null
        }
        & $Flutter test --no-pub *>> $taskLog
        if ($LASTEXITCODE -ne 0) { throw 'Frontend tests failed.' }
    }
    Invoke-FlutterBuildStep -BuildArguments @('build', 'windows', '--release', '--no-pub') -FailureMessage 'Windows build failed.'
    $bundle = Join-Path $frontend 'build\windows\x64\runner\Release'
    foreach ($artifact in @('car_dsp_lab.exe', 'flutter_windows.dll', 'data\app.so')) {
        if (-not (Test-Path -LiteralPath (Join-Path $bundle $artifact) -PathType Leaf)) {
            throw "The Windows build output is missing $artifact. See logs/windows_build.log."
        }
    }
    $destination = Join-Path $taskRoot 'bin\windows'
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $bundle 'data') -Destination $destination -Recurse -Force
    Get-ChildItem -LiteralPath $bundle -Filter '*.dll' | Copy-Item -Destination $destination -Force
    Copy-Item -LiteralPath (Join-Path $bundle 'car_dsp_lab.exe') -Destination $destination -Force
    Add-Content -LiteralPath $taskLog -Value "Ready: $destination\car_dsp_lab.exe" -Encoding utf8
} catch {
    $_ | Out-String | Add-Content -LiteralPath $taskLog -Encoding utf8
    throw
} finally {
    if ($taskPushed) { Pop-Location }
    # Delete only the link, never its target/source directory.
    if ([IO.Path]::GetFullPath($taskLink).StartsWith([IO.Path]::GetFullPath($env:TEMP) + '\')) {
        [IO.Directory]::Delete($taskLink)
    }
}
