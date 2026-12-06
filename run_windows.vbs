Option Explicit
Dim shell, files, folder, launcher
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
launcher = folder & "\car_dsp_lab\run_windows.vbs"
If Not files.FileExists(launcher) Then
    MsgBox "CAR DSP LAB launcher was not found: " & launcher, vbExclamation, "CAR DSP LAB"
    WScript.Quit 1
End If
shell.Run "wscript.exe """ & launcher & """", 0, False
