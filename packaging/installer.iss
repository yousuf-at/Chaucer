; Inno Setup script: builds dist\Chaucer-Setup.exe from dist\Chaucer\
#define AppVersion "0.3.0"
[Setup]
AppId={{6E1B3C52-7A1F-4B5E-9C0D-3A5C8E2F1B47}
AppName=Chaucer
AppVersion={#AppVersion}
AppPublisher=Chaucer
DefaultDirName={autopf}\Chaucer
DefaultGroupName=Chaucer
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=Chaucer-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Chaucer.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\Chaucer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Chaucer"; Filename: "{app}\Chaucer.exe"
Name: "{autodesktop}\Chaucer"; Filename: "{app}\Chaucer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Chaucer.exe"; Description: "Launch Chaucer"; Flags: nowait postinstall skipifsilent
; Your posts, settings and templates live in %APPDATA%\Chaucer and are kept when you uninstall or update.
