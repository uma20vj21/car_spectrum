Option Explicit
Dim shell, files, folder, command, result
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
command = """" & shell.ExpandEnvironmentStrings("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") & """ -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\install_app.ps1"""
result = shell.Run(command, 0, True)
If result = 0 Then
    MsgBox "CAR DSP LAB Android app is running. Tap SRC to select FM.", vbInformation, "CAR DSP LAB - Android"
Else
    MsgBox "Installation failed. See logs/android_app_install.log.", vbExclamation, "CAR DSP LAB - Android"
End If
