. (Join-Path $PSScriptRoot 'env.ps1')
$AudioBridgePythonTask = Join-Path $AndroidProjectTask '.venv\Scripts\python.exe'
$AudioBridgePackagesTask = & $AudioBridgePythonTask -c "import sys,tomllib; print('\n'.join(tomllib.load(open(sys.argv[1],'rb'))['project']['optional-dependencies']['android']))" (Join-Path $AndroidProjectTask 'pyproject.toml')
& $AudioBridgePythonTask -m pip install @AudioBridgePackagesTask *> (Join-Path $AndroidLogTask 'android_rpc_dependencies.log')
if ($LASTEXITCODE -ne 0) { throw 'Audio bridge dependencies failed. See logs/android_rpc_dependencies.log.' }
Write-Output 'Emulator audio bridge dependencies are ready.'
