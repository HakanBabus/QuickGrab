Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strPythonW = strDir & "\.venv\Scripts\pythonw.exe"
strAppPy = strDir & "\app.py"

If Not objFSO.FileExists(strPythonW) Then
    MsgBox "QuickGrab virtual environment (.venv) was not found." & vbCrLf & vbCrLf & _
           "Please run the setup commands first:" & vbCrLf & _
           "python -m venv .venv" & vbCrLf & _
           ".\.venv\Scripts\python.exe -m pip install -r requirements.txt", _
           vbExclamation, "QuickGrab - Setup Required"
    WScript.Quit 1
End If

objShell.CurrentDirectory = strDir
objShell.Run """" & strPythonW & """ """ & strAppPy & """", 0, False
