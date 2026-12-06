param([string]$FlutterRoot = 'C:\src\flutter')
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$taskLogs = Join-Path $taskRoot 'logs'
New-Item -ItemType Directory -Path $taskLogs -Force | Out-Null
$taskLog = Join-Path $taskLogs 'build_environment.log'
Set-Content -LiteralPath $taskLog -Value "Environment setup $(Get-Date -Format o)" -Encoding utf8
$flutter = Join-Path $FlutterRoot 'bin\flutter.bat'
if (-not (Test-Path -LiteralPath $flutter)) { throw "Install the stable Flutter SDK at $FlutterRoot first. See docs/WINDOWS_APP.md." }
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$instances = if (Test-Path -LiteralPath $vswhere) {
    & $vswhere -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 Microsoft.VisualStudio.Component.VC.CMake.Project -property installationPath
}
if (-not $instances) {
    $installer = Join-Path $taskRoot 'vendor\build\vs_buildtools.exe'
    New-Item -ItemType Directory -Path (Split-Path $installer) -Force | Out-Null
    Invoke-WebRequest -Uri 'https://aka.ms/vs/17/release/vs_buildtools.exe' -OutFile $installer
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw 'Microsoft installer signature validation failed.' }
    $process = Start-Process -FilePath $installer -ArgumentList '--quiet --wait --norestart --nocache --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended' -Verb RunAs -WindowStyle Hidden -PassThru
    $process.WaitForExit()
    if ($process.ExitCode -notin 0, 3010) { throw "Build Tools installation failed: $($process.ExitCode)" }
    Add-Content -LiteralPath $taskLog -Value "Build Tools exit: $($process.ExitCode)" -Encoding utf8
}
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$python = Join-Path $taskRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & py.exe -3 -m venv (Join-Path $taskRoot '.venv') *>> $taskLog
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& $python -m pip install --disable-pip-version-check -e "$taskRoot[dev]" *>> $taskLog
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
& $flutter doctor -v *>> $taskLog
Write-Output "Environment check saved: $taskLog"
