; Inno Setup script for Lucky's POE2 Utility Tools.
; Built by installer/build.ps1 (GitHub Actions). The installer carries its own
; Python with every package, so nothing else needs to be installed first.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Staging
  #define Staging "..\build\staging"
#endif

[Setup]
AppId={{7E3C2B4A-9D1F-4B8E-A6C2-1F5D3E8B9A40}
AppName=Lucky's POE2 Utility Tools
AppVersion={#AppVersion}
AppVerName=Lucky's POE2 Utility Tools {#AppVersion}
AppPublisher=Lucky
AppPublisherURL=https://github.com/luckyajinn/luckys-poe2-utility-tools
AppSupportURL=https://github.com/luckyajinn/luckys-poe2-utility-tools/issues
DefaultDirName={localappdata}\Programs\LuckysPOE2UtilityTools
DefaultGroupName=Lucky's POE2 Utility Tools
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=LuckysPOE2UtilityTools-Setup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; The app holds this mutex while it runs, so Setup asks you to close it first.
AppMutex=LuckysPOE2UtilityTools.SingleInstance
CloseApplications=force
LicenseFile=..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start when I sign in to Windows"; GroupDescription: "Shortcuts:"; Flags: unchecked

[InstallDelete]
; Installing over an older version: remove the old program files first, so
; nothing from earlier versions (update backups, old Python packages) is left
; behind. The data folder (settings, grades, logs, trade log) is kept.
Type: filesandordirs; Name: "{app}\luckys_tools"
Type: filesandordirs; Name: "{app}\luckys_tools.prev"
Type: filesandordirs; Name: "{app}\luckys_tools.bad"
Type: filesandordirs; Name: "{app}\python"
Type: files; Name: "{app}\data\update_pending.json"

[Files]
Source: "{#Staging}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Lucky's POE2 Utility Tools"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\Uninstall Lucky's POE2 Utility Tools"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Lucky's POE2 Utility Tools"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon
Name: "{userstartup}\Lucky's POE2 Utility Tools"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: startup

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launch.py"""; WorkingDir: "{app}"; Description: "Start Lucky's POE2 Utility Tools now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Program files left behind by updates. Your data folder (settings, grades,
; logs) is kept unless you delete it yourself.
Type: filesandordirs; Name: "{app}\luckys_tools"
Type: filesandordirs; Name: "{app}\luckys_tools.prev"
Type: filesandordirs; Name: "{app}\luckys_tools.bad"
Type: filesandordirs; Name: "{app}\python"
