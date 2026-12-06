Option Explicit
Dim shell, files, folder, command, result
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
command = """" & shell.ExpandEnvironmentStrings("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") & """ -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\verify_emulator.ps1"""
result = shell.Run(command, 0, True)
If result = 0 Then
    MsgBox "Android verification passed. The probe app is running.", vbInformation, "CAR DSP LAB - Android"
Else
    MsgBox "Android verification failed. See logs/android_emulator_verify.log.", vbExclamation, "CAR DSP LAB - Android"
End If
