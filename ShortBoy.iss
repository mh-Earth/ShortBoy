#define AppName "ShortBoy"
#define AppVersion "0.1.0"

[Setup]
AppId={{4280d06d-e269-4ee0-9924-9dddd9fed6ed}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\ShortBoy
DefaultGroupName={#AppName}
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\ShortBoy.exe
SetupIconFile=icon.ico
OutputDir=dist\installer
OutputBaseFilename=ShortBoy-Setup
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
CloseApplications=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "dist\release\ShortBoy\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ShortBoy"; Filename: "{app}\ShortBoy.exe"
Name: "{autodesktop}\ShortBoy"; Filename: "{app}\ShortBoy.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ShortBoy.exe"; Description: "Launch ShortBoy"; Flags: nowait postinstall skipifsilent
