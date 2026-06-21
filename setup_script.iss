; LLaMA.cpp Desktop — Inno Setup installer script
; Compile with Inno Setup Compiler (ISCC) to produce Setup.exe

#define MyAppName "LLaMA.cpp Desktop"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Local AI"
#define MyAppURL "https://github.com/ggerganov/llama.cpp"
#define MyAppExeName "LLaMA Desktop.exe"
#define SourceDir "dist\LLaMA Desktop"

[Setup]
AppId={{A1B2C3D4-1234-5678-9ABC-DEF012345678}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\README.md
OutputDir=installer_output
OutputBaseFilename=LLaMA_Desktop_Setup
Compression=lzma
SolidCompression=yes
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
WizardStyle=modern
SetupIconFile=app_icon.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startmenu"; Description: "{cm:CreateStartMenuFolder}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "quicklaunch"; Description: "Create Quick Launch icon"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked; OnlyBelowVersion: 0,6.1

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\LLaMA Desktop"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,LLaMA Desktop}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\LLaMA Desktop"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userappdata}\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\LLaMA Desktop.lnk"; Filename: "{app}\{#MyAppExeName}"; Tasks: quicklaunch; IconFilename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,LLaMA Desktop}"; Flags: nowait postinstall skipifsilent
