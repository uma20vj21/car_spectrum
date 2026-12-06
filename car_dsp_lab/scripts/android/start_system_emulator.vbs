Option Explicit
Dim shell, files, folder, result
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
result = shell.Run("powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\start_system_emulator.ps1""", 0, True)
If result <> 0 Then MsgBox "System DSP emulator could not start. See docs/development/ANDROID_SYSTEM_DSP.md.", vbExclamation, "CAR DSP LAB"
