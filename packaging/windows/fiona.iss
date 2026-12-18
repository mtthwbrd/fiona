; Inno Setup script for Fiona. Per-user install, no admin needed.
#ifndef VERSION
  #define VERSION "dev"
#endif

[Setup]
AppId={{8C7F3B5E-2E0C-4E4B-9F3A-F10AF10A0001}
AppName=Fiona
AppVersion={#VERSION}
AppPublisher=Matt Bird
DefaultDirName={localappdata}\Programs\Fiona
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\out
OutputBaseFilename=Fiona-Setup-{#VERSION}
SetupIconFile=..\..\build\fiona.ico
UninstallDisplayIcon={app}\Fiona.exe
UninstallDisplayName=Fiona
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Tasks]
Name: "startup"; Description: "Start Fiona when I log in"

[Files]
Source: "..\..\dist\Fiona\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Fiona"; Filename: "{app}\Fiona.exe"

[Registry]
; Same entry her own "Start when I log in" setting manages
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Fiona"; ValueData: """{app}\Fiona.exe"""; Tasks: startup
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Fiona"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Fiona.exe"; Description: "Meet Fiona"; Flags: nowait postinstall skipifsilent
; When she updates herself the install is silent: start her again afterwards
Filename: "{app}\Fiona.exe"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM Fiona.exe /F"; Flags: runhidden; RunOnceId: "StopFiona"
