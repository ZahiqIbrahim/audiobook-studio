[Setup]
AppId={{F24751A6-9539-47DF-AFF6-F7B004FEFC28}
AppName=Audiobook Studio
AppVersion=1.0.0
VersionInfoVersion=1.0.0.0
DefaultDirName={userdocs}\Audiobook Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\..\release
OutputBaseFilename=AudiobookStudio-Setup-x64
SetupIconFile=..\build\studio.ico
UninstallDisplayIcon={app}\Audiobook Studio.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\..\release\Audiobook Studio\*"; DestDir: "{app}"; Excludes: "Data\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Audiobook Studio"; Filename: "{app}\Audiobook Studio.exe"
Name: "{autodesktop}\Audiobook Studio"; Filename: "{app}\Audiobook Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Audiobook Studio.exe"; Description: "Open Audiobook Studio"; Flags: nowait postinstall skipifsilent
