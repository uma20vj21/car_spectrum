# Equalizer APO 1.4.2 installation for the already-authorized local DSP task.
# Endpoint registration follows the project's GPL-2.0-or-later DeviceAPOInfo.cpp
# SFX/EFX method. Official binaries are used without modification.
param([switch]$Rollback, [switch]$Resume, [switch]$Trace)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$reportDirectory = Join-Path $taskRoot 'reports'
$backupDirectory = Join-Path $taskRoot 'backups'
New-Item -ItemType Directory -Path $reportDirectory, $backupDirectory -Force | Out-Null
$reportPath = Join-Path $reportDirectory 'windows_insert_setup_result.json'
$backupPath = Join-Path $backupDirectory 'windows_insert_setup_backup.json'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Administrator rights are required.'
}
. (Join-Path $PSScriptRoot 'registry_helpers.ps1')

try {
    if ($Trace) {
        $key = $machine.OpenSubKey($apoPath, $true)
        $key.SetValue('EnableTrace', 'true'); $key.Dispose()
        Restart-Audio
        @{ success=$true; trace='running' } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
        Start-Sleep -Seconds 30
        $logDirectory = Join-Path $taskRoot 'logs\apo'
        New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
        $logs = @("$env:SystemRoot\Temp\EqualizerAPO.log", "$env:SystemRoot\SystemTemp\EqualizerAPO.log", "$env:SystemRoot\ServiceProfiles\LocalService\AppData\Local\Temp\EqualizerAPO.log", "$env:SystemRoot\ServiceProfiles\NetworkService\AppData\Local\Temp\EqualizerAPO.log", "$env:SystemRoot\System32\config\systemprofile\AppData\Local\Temp\EqualizerAPO.log")
        for ($i=0; $i -lt $logs.Count; $i++) {
            if (Test-Path -LiteralPath $logs[$i]) { Copy-Item -LiteralPath $logs[$i] -Destination (Join-Path $logDirectory "engine_$i.log") -Force }
        }
        $key = $machine.OpenSubKey($apoPath, $true)
        $key.SetValue('EnableTrace', 'false'); $key.Dispose()
        Restart-Audio
        @{ success=$true; trace='collected' } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
        exit 0
    }
    if ($Rollback) {
        $backup = Get-Content -LiteralPath $backupPath -Raw | ConvertFrom-Json | ConvertTo-Hashtable
        foreach ($snapshot in $backup.endpoints) { Restore-Snapshot $snapshot.fx; Restore-Snapshot $snapshot.parent }
        Restore-Snapshot $backup.audio
        $registration = Start-Process -FilePath "$env:SystemRoot\System32\regsvr32.exe" -ArgumentList @('/u', '/s', ('"' + (Join-Path $backup.install 'EqualizerAPO.dll') + '"')) -WorkingDirectory $backup.install -WindowStyle Hidden -Wait -PassThru
        if ($registration.ExitCode -ne 0) { throw "DLL unregister failed: $($registration.ExitCode)." }
        $machine.DeleteSubKeyTree($apoPath, $false)
        Restart-Audio
        @{ success=$true; rolled_back=$true } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
        exit 0
    }
    if (-not $Resume -and $null -ne $machine.OpenSubKey($apoPath)) { throw 'An Equalizer APO installation already exists; refusing to overwrite it.' }
    if (-not $Resume -and (Test-Path -LiteralPath $backupPath)) { throw 'A setup backup already exists. Check prior setup results before retrying.' }
    $install = Join-Path $env:ProgramFiles 'EqualizerAPO'
    if (-not $Resume -and (Test-Path -LiteralPath $install)) { throw 'Install directory already exists; refusing to overwrite it.' }
    $runtime = Join-Path $taskRoot 'vendor\equalizer_apo\equalizerapo-runtime'
    if (-not (Test-Path -LiteralPath (Join-Path $runtime 'EqualizerAPO.dll'))) { throw 'Official Equalizer APO files are missing.' }
    $endpoints = @()
    if ($Resume) {
        $backup = Get-Content -LiteralPath $backupPath -Raw | ConvertFrom-Json | ConvertTo-Hashtable
        if ($backup.install -ne $install) { throw 'Backup install target mismatch.' }
        $endpoints = $backup.endpoints
    } else {
      $parent = $machine.OpenSubKey($renderPath)
      foreach ($guid in $parent.GetSubKeyNames()) {
        $path = "$renderPath\$guid"
        $device = $machine.OpenSubKey($path)
        $state = $device.GetValue('DeviceState')
        $device.Dispose()
        if ($state -eq 1) { $endpoints += @{ guid=$guid; parent=(Snapshot-Key $path); fx=(Snapshot-Key "$path\FxProperties") } }
      }
      $parent.Dispose()
    }
    if ($endpoints.Count -eq 0) { throw 'No active playback endpoints found.' }
    if (-not $Resume) {
        $backup = @{ endpoints=$endpoints; audio=(Snapshot-Key $audioPath); install=$install; timestamp=(Get-Date -Format o) }
        $backup | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $backupPath -Encoding utf8
        New-Item -ItemType Directory -Path $install | Out-Null
    }
    foreach ($item in Get-ChildItem -LiteralPath $runtime) {
        if ($Resume -and $item.Name -eq 'config') { continue }
        if ($item.Name -ne '$PLUGINSDIR' -and $item.Name -ne 'Benchmark-car-dsp-test.exe') {
            Copy-Item -LiteralPath $item.FullName -Destination $install -Recurse -Force
        }
    }
    $config = Join-Path $install 'config'
    if (-not (Test-Path -LiteralPath (Join-Path $config 'config.txt'))) {
        '# CAR DSP LAB: no processing until the controller starts.' | Set-Content -LiteralPath (Join-Path $config 'config.txt') -Encoding utf8
    }
    $acl = Get-Acl -LiteralPath $config
    # Same config folder write access as the official installer. DLL installation
    # remains under Program Files' normal administrator-only permissions.
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-32-545'), 'Modify', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
    Set-Acl -LiteralPath $config -AclObject $acl
    $key = $machine.CreateSubKey($apoPath)
    $key.SetValue('InstallPath', $install)
    $key.SetValue('ConfigPath', $config)
    $key.SetValue('EnableTrace', 'false')
    $key.Dispose()
    $key = $machine.CreateSubKey($audioPath)
    $key.SetValue('DisableProtectedAudioDG', 1, [Microsoft.Win32.RegistryValueKind]::DWord)
    $key.Dispose()
    $registration = Start-Process -FilePath "$env:SystemRoot\System32\regsvr32.exe" -ArgumentList @('/s', ('"' + (Join-Path $install 'EqualizerAPO.dll') + '"')) -WorkingDirectory $install -WindowStyle Hidden -Wait -PassThru
    if ($registration.ExitCode -ne 0) { throw "Official APO DLL registration failed: $($registration.ExitCode)." }
    foreach ($entry in $endpoints) {
        $child = $machine.CreateSubKey("$apoPath\Child APOs\$($entry.guid)")
        $original = @{}
        foreach ($slot in 1,2,5,6,7) {
            $name = "$fxGuid,$slot"
            $value = if (-not $entry.fx.exists) { '!KEY' } elseif ($entry.fx.values.ContainsKey($name)) { $entry.fx.values[$name].value } else { '!VALUE' }
            $original[$slot] = $value
            $child.SetValue($name, $value)
        }
        $pre = $original[5]; $post = $original[7]
        if ($pre -eq '!VALUE' -and $post -eq '!VALUE') { $pre=$original[1]; $post=$original[2] }
        if ($pre.StartsWith('!')) { $pre='' }
        if ($post.StartsWith('!')) { $post='' }
        $child.SetValue('PreMixChild', $pre); $child.SetValue('PostMixChild', $post)
        $child.SetValue('AllowSilentBufferModification', 'true'); $child.SetValue('Version', '2')
        $child.Dispose()
        Make-Writable $entry.parent.path
        if ($entry.fx.exists) { Make-Writable $entry.fx.path }
        $fx = $machine.CreateSubKey($entry.fx.path)
        foreach ($slot in 1,2) { $fx.DeleteValue("$fxGuid,$slot", $false) }
        $fx.SetValue("$fxGuid,5", $preGuid); $fx.SetValue("$fxGuid,7", $postGuid)
        foreach ($slot in 5,7) {
            $name = "{d3993a3f-99c2-4402-b5ec-a92a0367664b},$slot"
            if ($null -eq $fx.GetValue($name)) { $fx.SetValue($name, [string[]]@('{C18E2F7E-933D-4965-B7D1-1EEF228D2AF3}'), [Microsoft.Win32.RegistryValueKind]::MultiString) }
        }
        $fx.DeleteValue('{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5', $false)
        if ($entry.fx.exists) {
            $security = [Security.AccessControl.RegistrySecurity]::new()
            $security.SetSecurityDescriptorSddlForm($entry.fx.acl)
            $fx.SetAccessControl($security)
        }
        $fx.Dispose()
        # Restore the parent's original owner/ACL after creating the Fx key.
        $key = $machine.OpenSubKey($entry.parent.path, $true)
        $security = [Security.AccessControl.RegistrySecurity]::new()
        $security.SetSecurityDescriptorSddlForm($entry.parent.acl)
        $key.SetAccessControl($security); $key.Dispose()
    }
    Restart-Audio
    @{ success=$true; install=$install; endpoint_guids=@($endpoints | ForEach-Object guid); audio_restarted=$true } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $reportPath -Encoding utf8
} catch {
    @{ success=$false; error=$_.Exception.Message; backup=$backupPath; action='Review backup and use -Rollback if partial registration occurred.' } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
    exit 1
} finally { $machine.Dispose() }
