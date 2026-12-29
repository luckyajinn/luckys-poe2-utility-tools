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

[Code]
{ "Choose your tools": a page after the install folder. The picked tools go to
  data\install_tools.txt, which the app applies once on its next start. The app
  keeps data\tools_selected.txt up to date, so installing over an existing
  copy starts with the same tools ticked. Silent installs (the updater) skip
  the page and change nothing, unless given /TOOLS=cx,br (Exchange cx,
  Expedition logbook lb, Breach br). }
var
  ToolsPage: TInputOptionWizardPage;
  ToolsLoaded: Boolean;

function ToolKey(I: Integer): String;
begin
  case I of
    1: Result := 'cx';
    2: Result := 'lb';
  else
    Result := 'br';
  end;
end;

procedure InitializeWizard;
begin
  ToolsPage := CreateInputOptionPage(wpSelectDir,
    'Choose your tools', 'Which tools do you want to use?',
    'Tick the tools you want. You can change this later in Settings, Tools, ' +
    'without installing again.', False, False);
  ToolsPage.Add('Overlay and OCR (required): window, screen reading, updates, tray');
  ToolsPage.Add('Exchange: loop rates (F1), trade log (F10), stash value (F11)');
  ToolsPage.Add('Expedition logbook: rumour grades (F4), auto read (F5)');
  ToolsPage.Add('Breach: Hiveblood tracking (F10), Genesis Tree balance (F11)');
  ToolsPage.Values[0] := True;
  ToolsPage.Values[1] := True;
  ToolsPage.Values[2] := True;
  ToolsPage.Values[3] := True;
  ToolsPage.CheckListBox.ItemEnabled[0] := False;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Saved: AnsiString;
  I: Integer;
begin
  { Installing over an existing copy: tick the tools it has turned on. }
  if (CurPageID = ToolsPage.ID) and not ToolsLoaded then
  begin
    ToolsLoaded := True;
    if LoadStringFromFile(AddBackslash(WizardDirValue) + 'data\tools_selected.txt', Saved)
       and (Trim(String(Saved)) <> '') then
      for I := 1 to 3 do
        ToolsPage.Values[I] := Pos(ToolKey(I), String(Saved)) > 0;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = ToolsPage.ID) and not (ToolsPage.Values[1] or ToolsPage.Values[2]
     or ToolsPage.Values[3]) then
  begin
    MsgBox('Pick at least one tool.', mbInformation, MB_OK);
    Result := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Picked: String;
  I: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  if WizardSilent then
    Picked := ExpandConstant('{param:TOOLS|}')
  else
  begin
    Picked := '';
    for I := 1 to 3 do
      if ToolsPage.Values[I] then
      begin
        if Picked <> '' then
          Picked := Picked + ',';
        Picked := Picked + ToolKey(I);
      end;
  end;
  if Picked <> '' then
  begin
    ForceDirectories(ExpandConstant('{app}\data'));
    SaveStringToFile(ExpandConstant('{app}\data\install_tools.txt'), Picked, False);
  end;
end;
