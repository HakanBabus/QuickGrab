#ifndef AppVersion
  #define AppVersion "2.0.2"
#endif

[Setup]
AppId={{8F6E2C5A-4B1D-4E92-9A3C-7D2F5E8B1A90}
AppName=QuickGrab
AppVersion={#AppVersion}
AppPublisher=HakanBabus
AppPublisherURL=https://github.com/HakanBabus/QuickGrab
AppSupportURL=https://github.com/HakanBabus/QuickGrab/issues
AppUpdatesURL=https://github.com/HakanBabus/QuickGrab/releases
DefaultDirName={autopf}\QuickGrab
DefaultGroupName=QuickGrab
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=QuickGrab-Setup
SetupIconFile=app_icon.ico
UninstallDisplayIcon={app}\QuickGrab.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Start QuickGrab automatically with Windows (in tray)"; GroupDescription: "Startup:"

[Files]
Source: "dist\QuickGrab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "app_icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\QuickGrab"; Filename: "{app}\QuickGrab.exe"; IconFilename: "{app}\app_icon.ico"
Name: "{autodesktop}\QuickGrab"; Filename: "{app}\QuickGrab.exe"; IconFilename: "{app}\app_icon.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "QuickGrab"; ValueData: """{app}\QuickGrab.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\QuickGrab.exe"; Description: "{cm:LaunchProgram,QuickGrab}"; Flags: nowait postinstall skipifsilent shellexec
Filename: "{app}\QuickGrab.exe"; Parameters: "--restarted"; Flags: nowait skipifnotsilent shellexec; Check: ShouldRelaunchSilent

[Code]
function ShouldRelaunchSilent: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
  begin
    if CompareText(ParamStr(I), '/RELAUNCH') = 0 then
    begin
      Result := True;
      Exit;
    end;
  end;
end;
