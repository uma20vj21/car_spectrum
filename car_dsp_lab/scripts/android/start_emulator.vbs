Option Explicit
Dim shell, files, folder, command, result
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
command = """" & shell.ExpandEnvironmentStrings("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") & """ -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\start_system_emulator.ps1"""
result = shell.Run(command, 0, True)
If result <> 0 Then
    MsgBox "Common DSP Emulator could not start. Close an already running system emulator first. See docs/development/ANDROID_SYSTEM_DSP.md.", vbExclamation, "CAR DSP LAB - Common DSP"
End If
