$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsPath = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsPath) { throw 'MSVC is required. Run setup_build.ps1 first.' }
$devShell = Join-Path $vsPath 'Common7\Tools\Launch-VsDevShell.ps1'
& $devShell -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
$taskBuild = Join-Path $taskRoot 'vendor\build\media'
$taskDestination = Join-Path $taskRoot 'bin\windows'
New-Item -ItemType Directory -Path $taskBuild,$taskDestination,(Join-Path $taskRoot 'logs') -Force | Out-Null
$taskArgs = @('/nologo','/std:c++17','/EHsc','/O2','/MT','/utf-8', (Join-Path $taskRoot 'native\media.cpp'),
    "/Fo$taskBuild\media.obj", "/Fe$taskDestination\media_watch.exe", '/link','windowsapp.lib','ole32.lib')
& cl.exe @taskArgs *> (Join-Path $taskRoot 'logs\media_build.log')
if ($LASTEXITCODE -ne 0) { throw 'Media bridge build failed. See logs/media_build.log.' }
