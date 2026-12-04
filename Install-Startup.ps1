param(
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonW = Join-Path $AppDir ".venv\Scripts\pythonw.exe"
$PythonExe = Join-Path $AppDir ".venv\Scripts\python.exe"
$AppPy = Join-Path $AppDir "app.py"
$IconPath = Join-Path $AppDir "app_icon.ico"

$StartupDir = [Environment]::GetFolderPath('Startup')
$StartMenuDir = Join-Path ([Environment]::GetFolderPath('StartMenu')) "Programs"

$ShortcutTargets = @(
    (Join-Path $StartupDir "QuickGrab.lnk"),
    (Join-Path $StartMenuDir "QuickGrab.lnk")
)

if ($Uninstall) {
    foreach ($LnkPath in $ShortcutTargets) {
        if (Test-Path $LnkPath) {
            Remove-Item -Path $LnkPath -Force
            Write-Output "Removed shortcut: $LnkPath"
        }
    }
    exit 0
}

if (-not (Test-Path $PythonW)) {
    Write-Error "Virtual environment not found at '$PythonW'. Run 'python -m venv .venv' and install requirements.txt first."
    exit 1
}

# Ensure icon exists before creating shortcuts
& $PythonExe -c "from app import ensure_icon_file; ensure_icon_file()"

$WshShell = New-Object -ComObject WScript.Shell

foreach ($LnkPath in $ShortcutTargets) {
    $Shortcut = $WshShell.CreateShortcut($LnkPath)
    $Shortcut.TargetPath = $PythonW
    if ($LnkPath -like "*Startup*") {
        $Shortcut.Arguments = "`"$AppPy`" --minimized"
    } else {
        $Shortcut.Arguments = "`"$AppPy`""
    }
    $Shortcut.WorkingDirectory = $AppDir
    $Shortcut.Description = "QuickGrab Media Downloader (Ctrl+Alt+D)"
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = $IconPath
    }
    $Shortcut.Save()
    Write-Output "Created shortcut: $LnkPath"
}
