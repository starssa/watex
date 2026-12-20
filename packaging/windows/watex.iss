; Inno Setup script: builds dist\WaTex-<version>-windows-x64-setup.exe
;   iscc /DAppVersion=0.1.0 packaging\windows\watex.iss      (after pyinstaller)
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F3E2B7A-4C1D-4E8B-9A2F-7D5C1B3E9A40}
AppName=WaTex
AppVersion={#AppVersion}
AppPublisher=starssa
AppPublisherURL=https://github.com/starssa/watex
DefaultDirName={autopf}\WaTex
DefaultGroupName=WaTex
DisableProgramGroupPage=yes
; installs for the current user without admin rights, or for everyone if the user chooses
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=WaTex-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\build\watex.ico
UninstallDisplayIcon={app}\WaTex.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "fileassoc"; Description: "Add WaTex to ""Open with"" for .tex files"; GroupDescription: "Files:"

[Files]
Source: "..\..\dist\WaTex\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\WaTex"; Filename: "{app}\WaTex.exe"
Name: "{autodesktop}\WaTex"; Filename: "{app}\WaTex.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.tex\OpenWithProgids"; ValueType: string; ValueName: "WaTex.tex"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\WaTex.tex"; ValueType: string; ValueName: ""; ValueData: "LaTeX document"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\WaTex.tex\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\WaTex.exe,0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\WaTex.tex\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\WaTex.exe"" ""%1"""; Tasks: fileassoc

[Run]
Filename: "{app}\WaTex.exe"; Description: "{cm:LaunchProgram,WaTex}"; Flags: nowait postinstall skipifsilent
