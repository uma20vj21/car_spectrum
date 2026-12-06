Option Explicit
Dim shell, files, folder, ps, arguments
Set shell = CreateObject("Shell.Application")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
ps = CreateObject("WScript.Shell").ExpandEnvironmentStrings("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe")
arguments = "-NoProfile -ExecutionPolicy Bypass -File """ & folder & "\enable_whpx.ps1"""
' Human must approve Windows' elevation prompt. No automatic reboot.
shell.ShellExecute ps, arguments, folder, "runas", 0
