; Finance Tracker — Inno Setup 6 Per-User Windows Installer
;
; User Data Safety:
;   User database, backups, logs, and wallet icons live in %APPDATA%\FinanceTracker\
;   and are created by the application at first launch.
;   This installer NEVER writes to, modifies, or deletes %APPDATA%\FinanceTracker\
;   during install, upgrade, or uninstall.

#ifndef AppVersion
  #define AppVersion "1.0.1"
#endif

#define AppName "Finance Tracker"
#define AppExeName "FinanceTracker.exe"
#define AppUserModelId "FinanceTracker.App.1"

[Setup]
AppId={{B47E6A91-3C52-4D8F-9A1E-72F04C8D51E3}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={autopf}\FinanceTracker
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=FinanceTracker-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\FinanceTracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; AppUserModelID: "{#AppUserModelId}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon; AppUserModelID: "{#AppUserModelId}"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
