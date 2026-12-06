Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class AudioSetupPrivilege {
 [StructLayout(LayoutKind.Sequential)] struct LUID { public uint low; public int high; }
 [StructLayout(LayoutKind.Sequential)] struct TOKEN_PRIVILEGES { public int count; public LUID luid; public uint attributes; }
 [DllImport("advapi32.dll",SetLastError=true)] static extern bool OpenProcessToken(IntPtr p, uint a, out IntPtr t);
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool LookupPrivilegeValue(string s,string n,out LUID l);
 [DllImport("advapi32.dll",SetLastError=true)] static extern bool AdjustTokenPrivileges(IntPtr t,bool d,ref TOKEN_PRIVILEGES p,int n,IntPtr a,IntPtr b);
 [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
 public static void Enable(string name) {
   IntPtr token; LUID luid;
   if (!OpenProcessToken(GetCurrentProcess(),0x28,out token)) throw new Exception("OpenProcessToken failed");
   try {
     if (!LookupPrivilegeValue(null,name,out luid)) throw new Exception("Unknown privilege");
     TOKEN_PRIVILEGES p=new TOKEN_PRIVILEGES{count=1,luid=luid,attributes=2};
     if (!AdjustTokenPrivileges(token,false,ref p,0,IntPtr.Zero,IntPtr.Zero) || Marshal.GetLastWin32Error()!=0) throw new Exception("Privilege unavailable: "+name);
   } finally { CloseHandle(token); }
 }
}
'@
[AudioSetupPrivilege]::Enable('SeTakeOwnershipPrivilege')
[AudioSetupPrivilege]::Enable('SeRestorePrivilege')
$machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
$renderPath = 'SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render'
$apoPath = 'SOFTWARE\EqualizerAPO'
$audioPath = 'SOFTWARE\Microsoft\Windows\CurrentVersion\Audio'
$fxGuid = '{d04e05a6-594b-4fb6-a80d-01af5eed7d1d}'
$preGuid = '{eacd2258-fcac-4ff4-b36d-419e924a6d79}'
$postGuid = '{ec1cc9ce-faed-4822-828a-82a81a6f018f}'

function ConvertTo-Hashtable {
    param([Parameter(ValueFromPipeline=$true)]$InputObject)
    process {
        if ($null -eq $InputObject) { return $null }
        if ($InputObject -is [System.Collections.IDictionary]) { return $InputObject }
        if ($InputObject -is [System.Management.Automation.PSCustomObject]) {
            $result = @{}
            foreach ($property in $InputObject.PSObject.Properties) { $result[$property.Name] = ConvertTo-Hashtable $property.Value }
            return $result
        }
        if ($InputObject -is [array]) { return ,@($InputObject | ForEach-Object { ConvertTo-Hashtable $_ }) }
        return $InputObject
    }
}

function Restore-KeyAcl($snapshot) {
    $key = $machine.OpenSubKey($snapshot.path, $true)
    try {
        $security = [Security.AccessControl.RegistrySecurity]::new()
        $security.SetSecurityDescriptorSddlForm($snapshot.acl)
        $key.SetAccessControl($security)
    } finally { $key.Dispose() }
}

function Snapshot-Key([string]$path) {
    $key = $machine.OpenSubKey($path)
    if ($null -eq $key) { return @{ path=$path; exists=$false; values=@{}; acl=$null } }
    try {
        $values = @{}
        foreach ($name in $key.GetValueNames()) {
            $value = $key.GetValue($name)
            $kind = $key.GetValueKind($name).ToString()
            if ($kind -eq 'Binary') { $value = [Convert]::ToBase64String($value) }
            $values[$name] = @{ kind=$kind; value=$value }
        }
        return @{ path=$path; exists=$true; values=$values; acl=$key.GetAccessControl().GetSecurityDescriptorSddlForm('All') }
    } finally { $key.Dispose() }
}

function Make-Writable([string]$path) {
    $admin = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $key = $machine.OpenSubKey($path, [Microsoft.Win32.RegistryKeyPermissionCheck]::ReadWriteSubTree, [Security.AccessControl.RegistryRights]::TakeOwnership)
    try {
        $security = [Security.AccessControl.RegistrySecurity]::new()
        $security.SetOwner($admin)
        $key.SetAccessControl($security)
    } finally { $key.Dispose() }
    $key = $machine.OpenSubKey($path, [Microsoft.Win32.RegistryKeyPermissionCheck]::ReadWriteSubTree, [Security.AccessControl.RegistryRights]::ChangePermissions)
    try {
        $security = $key.GetAccessControl()
        $rule = [Security.AccessControl.RegistryAccessRule]::new($admin, 'FullControl', 'ContainerInherit', 'None', 'Allow')
        $security.AddAccessRule($rule)
        $key.SetAccessControl($security)
    } finally { $key.Dispose() }
}

function Restore-Snapshot($snapshot) {
    if (-not $snapshot.exists) {
        $machine.DeleteSubKeyTree($snapshot.path, $false)
        return
    }
    Make-Writable $snapshot.path
    $key = $machine.CreateSubKey($snapshot.path)
    try {
        foreach ($name in $key.GetValueNames()) { $key.DeleteValue($name, $false) }
        foreach ($name in $snapshot.values.Keys) {
            $saved = $snapshot.values[$name]
            $kind = [Enum]::Parse([Microsoft.Win32.RegistryValueKind], $saved.kind)
            $value = $saved.value
            if ($saved.kind -eq 'Binary') { $value = [Convert]::FromBase64String($value) }
            if ($saved.kind -eq 'MultiString') { $value = [string[]]$value }
            if ($saved.kind -eq 'DWord') { $value = [int]$value }
            $key.SetValue($name, $value, $kind)
        }
        $security = [Security.AccessControl.RegistrySecurity]::new()
        $security.SetSecurityDescriptorSddlForm($snapshot.acl)
        $key.SetAccessControl($security)
    } finally { $key.Dispose() }
}

function Restart-Audio {
    $service = Get-Service Audiosrv
    $dependencies = @($service.DependentServices | Where-Object Status -eq 'Running' | ForEach-Object Name)
    Stop-Service Audiosrv -Force
    Start-Service Audiosrv
    foreach ($name in $dependencies) { Start-Service $name }
}

