$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsPath = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsPath) { throw 'MSVC is required. Run setup_build.ps1 first.' }
& (Join-Path $vsPath 'Common7\Tools\Launch-VsDevShell.ps1') -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
$taskBuild = Join-Path $taskRoot 'vendor\build\audio'
$taskDestination = Join-Path $taskRoot 'src\car_dsp_lab\resources'
New-Item -ItemType Directory -Path $taskBuild,$taskDestination,(Join-Path $taskRoot 'logs') -Force | Out-Null
$taskArgs = @('/nologo','/std:c11','/TC','/O2','/MT','/LD','/utf-8','/D_CRT_SECURE_NO_WARNINGS',
    (Join-Path $taskRoot 'native\live.c'), "/Fo$taskBuild\live.obj",
    "/Fe$taskDestination\car_dsp_live_v260.dll", '/link', "/IMPLIB:$taskBuild\car_dsp_live_v260.lib")
& cl.exe @taskArgs *> (Join-Path $taskRoot 'logs\audio_build.log')
if ($LASTEXITCODE -ne 0) { throw 'Audio DSP build failed. See logs/audio_build.log.' }
$taskArgs = @('/nologo','/std:c11','/TC','/O2','/MT','/LD','/utf-8','/D_CRT_SECURE_NO_WARNINGS',
    (Join-Path $taskRoot 'native\dynamics.c'), "/Fo$taskBuild\dynamics.obj",
    "/Fe$taskDestination\car_dsp_dynamics_v260.dll", '/link', "/IMPLIB:$taskBuild\car_dsp_dynamics_v260.lib")
& cl.exe @taskArgs *>> (Join-Path $taskRoot 'logs\audio_build.log')
if ($LASTEXITCODE -ne 0) { throw 'Audio dynamics build failed. See logs/audio_build.log.' }
