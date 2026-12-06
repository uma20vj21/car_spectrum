# Register only the requested playback endpoint; keep existing APO/configuration.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^\{[0-9a-fA-F-]{36}\}$')][string]$EndpointGuid,
    [switch]$Rollback
)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$suffix = $EndpointGuid.Trim('{}')
$backupPath = Join-Path $taskRoot "backups\audio_device_$suffix.json"
$reportPath = Join-Path $taskRoot "reports\audio_device_registration_$suffix.json"
$logPath = Join-Path $taskRoot "logs\audio_device_setup.log"
New-Item -ItemType Directory -Path (Join-Path $taskRoot 'backups'), (Join-Path $taskRoot 'reports'), (Join-Path $taskRoot 'logs') -Force | Out-Null
$machine = $null
$changed = $false
$before = $null
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Administrator rights are required for audio device registration.'
    }
    . (Join-Path $PSScriptRoot 'registry_helpers.ps1')
    $parentPath = "$renderPath\$EndpointGuid"
    $fxPath = "$parentPath\FxProperties"
    $childPath = "$apoPath\Child APOs\$EndpointGuid"
    $apo = $machine.OpenSubKey($apoPath)
    if ($null -eq $apo) { throw 'Install Equalizer APO before registering a new device.' }
    $install = $apo.GetValue('InstallPath'); $apo.Dispose()
    if (-not (Test-Path -LiteralPath (Join-Path $install 'EqualizerAPO.dll'))) { throw 'Equalizer APO installation is incomplete.' }
    if ($Rollback) {
        $saved = Get-Content -LiteralPath $backupPath -Raw | ConvertFrom-Json | ConvertTo-Hashtable
        if ($saved.guid -ne $EndpointGuid) { throw 'Backup endpoint mismatch.' }
        Make-Writable $saved.parent.path
        Restore-Snapshot $saved.fx
        Restore-Snapshot $saved.child
        Restore-KeyAcl $saved.parent
        Restart-Audio
        @{ success=$true; rolled_back=$true; endpoint=$EndpointGuid } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
        exit 0
    }
    $before = @{ guid=$EndpointGuid; parent=(Snapshot-Key $parentPath); fx=(Snapshot-Key $fxPath); child=(Snapshot-Key $childPath); timestamp=(Get-Date -Format o) }
    if (-not $before.parent.exists) { throw 'Playback endpoint does not exist.' }
    if ($before.fx.exists -and $before.fx.values["$fxGuid,7"].value -eq $postGuid -and -not $before.fx.values['{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5'].value) {
        @{ success=$true; already_registered=$true; endpoint=$EndpointGuid } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
        exit 0
    }
    if (-not (Test-Path -LiteralPath $backupPath)) {
        $before | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $backupPath -Encoding utf8
    }
    $changed = $true
    Make-Writable $parentPath
    if ($before.fx.exists) { Make-Writable $fxPath }
    # Do not replace a saved manufacturer chain when enabling an existing APO.
    if (-not $before.child.exists) {
        $child = $machine.CreateSubKey($childPath)
        try {
            $original = @{}
            foreach ($slot in 1,2,5,6,7) {
                $name = "$fxGuid,$slot"
                $value = if (-not $before.fx.exists) { '!KEY' } elseif ($before.fx.values.ContainsKey($name)) { $before.fx.values[$name].value } else { '!VALUE' }
                $original[$slot] = $value
                $child.SetValue($name, $value)
            }
            $pre=$original[5]; $post=$original[7]
            if ($pre -eq '!VALUE' -and $post -eq '!VALUE') { $pre=$original[1]; $post=$original[2] }
            if ($pre.StartsWith('!') -or $pre -eq $preGuid) { $pre='' }
            if ($post.StartsWith('!') -or $post -eq $postGuid) { $post='' }
            $child.SetValue('PreMixChild', $pre); $child.SetValue('PostMixChild', $post)
            $child.SetValue('AllowSilentBufferModification', 'true'); $child.SetValue('Version', '2')
        } finally { $child.Dispose() }
    }
    $fx = $machine.CreateSubKey($fxPath)
    try {
        foreach ($slot in 1,2) { $fx.DeleteValue("$fxGuid,$slot", $false) }
        $fx.SetValue("$fxGuid,5", $preGuid); $fx.SetValue("$fxGuid,7", $postGuid)
        foreach ($slot in 5,7) {
            $name="{d3993a3f-99c2-4402-b5ec-a92a0367664b},$slot"
            if ($null -eq $fx.GetValue($name)) { $fx.SetValue($name, [string[]]@('{C18E2F7E-933D-4965-B7D1-1EEF228D2AF3}'), [Microsoft.Win32.RegistryValueKind]::MultiString) }
        }
        $fx.DeleteValue('{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5', $false)
    } finally { $fx.Dispose() }
    if ($before.fx.exists) { Restore-KeyAcl $before.fx }
    else {
        # A new Fx key inherits only the device's original permissions.
        $originalAcl = [Security.AccessControl.RegistrySecurity]::new()
        $originalAcl.SetSecurityDescriptorSddlForm($before.parent.acl)
        $key = $machine.OpenSubKey($fxPath, $true)
        try { $key.SetAccessControl($originalAcl) } finally { $key.Dispose() }
    }
    Restore-KeyAcl $before.parent
    Restart-Audio
    @{ success=$true; endpoint=$EndpointGuid; audio_restarted=$true; backup=$backupPath } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
} catch {
    $message = $_.Exception.Message
    $restored = $false
    if ($changed -and $null -ne $before) {
        try {
            Make-Writable $before.parent.path
            Restore-Snapshot $before.fx
            Restore-Snapshot $before.child
            Restore-KeyAcl $before.parent
            Restart-Audio
            $restored = $true
        } catch { Add-Content -LiteralPath $logPath -Value $_ -Encoding utf8 }
    }
    Add-Content -LiteralPath $logPath -Value ("{0:o} {1}" -f (Get-Date), $message) -Encoding utf8
    @{ success=$false; error=$message; restored=$restored; endpoint=$EndpointGuid } | ConvertTo-Json | Set-Content -LiteralPath $reportPath -Encoding utf8
    exit 1
} finally { if ($null -ne $machine) { $machine.Dispose() } }
