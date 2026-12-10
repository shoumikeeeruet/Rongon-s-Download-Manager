; Inno Setup script for Rongon's Download Manager
#define AppName "Rongon's Download Manager"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6C3E9B5A-1D47-4C1F-9B7E-52A7D0F3B1A9}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Shoumik Zaman Rongon
DefaultDirName={autopf}\Rongons Download Manager
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\RongonsDM.exe
OutputDir=out
OutputBaseFilename=Rongons-Download-Manager-Setup
SetupIconFile=assets\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Extra:"
Name: "autostart"; Description: "Start with Windows (in the tray)"; GroupDescription: "Extra:"

[Files]
Source: "dist\RongonsDM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\RongonsDM.exe"
Name: "{group}\Browser extension folder"; Filename: "{app}\_internal\extension"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\RongonsDM.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RongonsDM"; ValueData: """{app}\RongonsDM.exe"" --tray"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\RongonsDM.exe"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/f /im RongonsDM.exe"; Flags: runhidden; RunOnceId: "KillApp"
