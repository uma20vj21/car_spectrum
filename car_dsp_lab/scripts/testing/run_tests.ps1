param([ValidateSet('all','python','flutter','android')][string]$Suite = 'all', [switch]$DeviceTests)
$ErrorActionPreference = 'Stop'
$TestRootTask = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$TestLogTask = Join-Path $TestRootTask 'logs'
$TestFlutterTask = 'C:\src\flutter\bin\flutter.bat'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:CAR_DSP_ROOT = $TestRootTask
New-Item -ItemType Directory -Path $TestLogTask -Force | Out-Null

function Invoke-TestTask {
    param([string]$Executable, [string[]]$Arguments, [string]$Log)
    $TestPreferenceTask = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Executable @Arguments 2>&1 | Out-File -LiteralPath $Log -Encoding utf8
        $TestExitTask = $LASTEXITCODE
    } finally { $ErrorActionPreference = $TestPreferenceTask }
    Get-Content -LiteralPath $Log -Tail 5
    if ($TestExitTask -ne 0) { throw "Tests failed: $Log (exit $TestExitTask)" }
}

Push-Location -LiteralPath $TestRootTask
try {
    if ($Suite -in @('all','python')) {
        Invoke-TestTask -Executable (Join-Path $TestRootTask '.venv\Scripts\python.exe') -Arguments @('-m','unittest','discover','-s','tests','-v') -Log (Join-Path $TestLogTask 'tests_python.log')
    }
    if ($Suite -in @('all','flutter')) {
        $TestReportTask = Join-Path $TestRootTask ('reports\tests\flutter_' + (Get-Date -Format 'yyyyMMdd_HHmmss_fff'))
        $env:CAR_DSP_REPORT_DIR = $TestReportTask
        foreach ($TestReportFolderTask in @('controls','dpx770_polish','ui_revision','radio_text')) {
            New-Item -ItemType Directory -Path (Join-Path $TestReportTask $TestReportFolderTask) -Force | Out-Null
        }
        $TestFrontendTask = Join-Path $TestRootTask 'src\car_dsp_lab\views\spectrum'
        $TestLinkTask = [IO.Path]::GetFullPath((Join-Path $env:TEMP 'car_dsp_test_frontend'))
        if (Test-Path -LiteralPath $TestLinkTask) {
            throw 'Temporary frontend test path is already in use.'
        }
        New-Item -ItemType Junction -Path $TestLinkTask -Target $TestFrontendTask | Out-Null
        Push-Location -LiteralPath $TestLinkTask
        try {
            if (Test-Path -LiteralPath '.flutter-plugins-dependencies') {
                & (Join-Path $TestRootTask 'scripts\windows\plugin_links.ps1') -Frontend $TestFrontendTask
            }
            if (-not (Test-Path -LiteralPath '.dart_tool\package_config.json')) {
                Invoke-TestTask -Executable $TestFlutterTask -Arguments @('pub','get','--offline') -Log (Join-Path $TestLogTask 'tests_flutter_dependencies.log')
            }
            Invoke-TestTask -Executable $TestFlutterTask -Arguments @('test','--no-pub','--reporter','expanded') -Log (Join-Path $TestLogTask 'tests_flutter.log')
            Write-Output "Flutter reports: $TestReportTask"
        } finally {
            Pop-Location
            # Non-recursive removal of this junction only, never its source.
            $TestLinkItemTask = Get-Item -LiteralPath $TestLinkTask
            if (($TestLinkItemTask.Attributes -band [IO.FileAttributes]::ReparsePoint) -and
                $TestLinkItemTask.Target -eq $TestFrontendTask -and
                $TestLinkTask -eq [IO.Path]::GetFullPath((Join-Path $env:TEMP 'car_dsp_test_frontend'))) {
                [IO.Directory]::Delete($TestLinkTask)
            }
        }
    }
    if ($Suite -eq 'android') {
        $AndroidTestArgsTask = @('-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $TestRootTask 'scripts\android\build_app.ps1'),'-NativeTests')
        if ($DeviceTests) { $AndroidTestArgsTask += '-DeviceTests' }
        Invoke-TestTask -Executable (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -Arguments $AndroidTestArgsTask -Log (Join-Path $TestLogTask 'tests_android.log')
    }
    Write-Output "Tests passed: $Suite"
} finally { Pop-Location }
