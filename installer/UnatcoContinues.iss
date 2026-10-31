; Shared portable backend. No PowerShell, .NET, system Python or cmd.exe needed.
#ifndef Target
  #define Target "vanilla"
#endif
#ifndef AppVersion
  #define AppVersion "0.1.1"
#endif
#ifndef BuildOutput
  #define BuildOutput "..\build\installer"
#endif
#if Target == "vanilla"
  #define GameName "Deus Ex"
  #define Payload "UnatcoMaps\Setup"
  #define GameExe "System\DeusEx.exe"
  #define GameIni "DeusEx.ini"
  #define GameUserIni "User.ini"
  #define AppIdGuid "{{6C1E2B7A-3D4F-4E6B-9A21-0D5E8C7B1F01}"
  #define OutName "UNATCO-Continues-DeusEx-Setup-" + AppVersion
#else
  #define GameName "Deus Ex: Revision"
  #define Payload "Revision\UnatcoMaps\Setup"
  #define GameExe "Revision\System\Revision.exe"
  #define GameIni "Revision.ini"
  #define GameUserIni "RevisionUser.ini"
  #define AppIdGuid "{{6C1E2B7A-3D4F-4E6B-9A21-0D5E8C7B1F02}"
  #define OutName "UNATCO-Continues-Revision-Setup-" + AppVersion
#endif

[Setup]
#ifdef TestMode
AppId=UnatcoPortablePrivateTest-{#Target}
#else
AppId={#AppIdGuid}
#endif
AppName=UNATCO Continues for {#GameName}
AppVersion={#AppVersion}
AppPublisher=Gabby
DefaultDirName={code:GameDir}
AppendDefaultDirName=no
DirExistsWarning=no
DisableProgramGroupPage=yes
#ifdef TestMode
UsePreviousAppDir=no
#else
UsePreviousAppDir=yes
#endif
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir={#BuildOutput}
OutputBaseFilename={#OutName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=UNATCO Continues for {#GameName}
InfoBeforeFile={#Stage}\BEFORE.txt
#ifdef TestMode
Uninstallable=no
CreateUninstallRegKey=no
#endif

[Messages]
SelectDirLabel3=Choose your {#GameName} game folder.
SelectDirBrowseLabel=Choose the game folder containing System and Maps. In Bottles, run Setup inside the same bottle as the game. For Steam/Proton, use the game's existing prefix.

[Files]
Source: "{#Stage}\*"; DestDir: "{app}\{#Payload}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\*"; DestDir: "{tmp}\UnatcoPreflight"; Flags: dontcopy recursesubdirs createallsubdirs

[UninstallRun]
Filename: "{app}\{#Payload}\runtime\python.exe"; Parameters: "-I ""{app}\{#Payload}\install_portable.py"" uninstall --target {#Target} --game ""{app}"" --log ""{app}\Unatco-uninstall.log"""; Flags: runhidden waituntilterminated; RunOnceId: "UnatcoUninstall"

[Code]
var
  ConfigPage: TInputDirWizardPage;
  ConfigGame: String;

function GameDir(Param: String): String;
var steam: String;
begin
  Result := ExpandConstant('{commonpf32}\Steam\steamapps\common\Deus Ex');
  if RegQueryStringValue(HKCU, 'Software\Valve\Steam', 'SteamPath', steam) then
  begin
    StringChangeEx(steam, '/', '\', True);
    if FileExists(steam + '\steamapps\common\Deus Ex\{#GameExe}') then
      Result := steam + '\steamapps\common\Deus Ex';
  end;
end;

function DefaultConfig: String;
begin
#if Target == "vanilla"
  Result := AddBackslash(WizardDirValue) + 'System';
  if FileExists(Result + '\DeusExe.u') and FileExists(ExpandConstant('{userdocs}\Deus Ex\System\DeusEx.ini')) then
    Result := ExpandConstant('{userdocs}\Deus Ex\System');
#else
  Result := AddBackslash(WizardDirValue) + 'Revision\System';
#endif
end;

procedure InitializeWizard();
begin
  ConfigPage := CreateInputDirPage(wpSelectDir, 'Game configuration',
    'Which INI folder does your launcher use?',
    'Select the folder containing {#GameIni} and {#GameUserIni}. Kentie / Deus Exe can use Documents\Deus Ex\System. Close the game before continuing.', False, '');
  ConfigPage.Add('Configuration folder:');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = ConfigPage.ID) and (ConfigGame <> WizardDirValue) then
  begin
    ConfigGame := WizardDirValue;
    ConfigPage.Values[0] := ExpandConstant('{param:CONFIGDIR|}');
    if ConfigPage.Values[0] = '' then ConfigPage.Values[0] := DefaultConfig;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not FileExists(AddBackslash(WizardDirValue) + '{#GameExe}') then
  begin
    MsgBox('{#GameName} was not found here. Select the game folder, inside the same Wine/Bottles prefix as the game.', mbError, MB_OK);
    Result := False;
  end;
  if (CurPageID = ConfigPage.ID) and not FileExists(AddBackslash(ConfigPage.Values[0]) + '{#GameIni}') then
  begin
    MsgBox('{#GameIni} was not found here. Start the game once, close it, and choose the INI folder used by your launcher.', mbError, MB_OK);
    Result := False;
  end;
end;

function Diagnostics(LogPath: String): String;
var Data: AnsiString;
begin
  Result := 'See ' + LogPath;
  if LoadStringFromFile(LogPath, Data) then
    Result := String(Data);
end;

function RunBackend(Folder, Action, LogPath: String): Boolean;
var Code: Integer; Config: String;
begin
  Config := ExpandConstant('{param:CONFIGDIR|}');
  if Config = '' then Config := ConfigPage.Values[0];
  if Config = '' then Config := DefaultConfig;
  Result := Exec(Folder + '\runtime\python.exe', '-I "' + Folder + '\install_portable.py" ' + Action +
    ' --game "' + WizardDirValue + '" --config-dir "' + Config + '" --log "' + LogPath + '"',
    Folder, SW_HIDE, ewWaitUntilTerminated, Code);
  Result := Result and (Code = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Folder, LogPath: String;
begin
  Result := '';
  ExtractTemporaryFiles('{tmp}\UnatcoPreflight\*');
  Folder := ExpandConstant('{tmp}\UnatcoPreflight');
  LogPath := ExpandConstant('{tmp}\Unatco-preflight.log');
  if not RunBackend(Folder, 'check', LogPath) then
    Result := 'The game files or configuration could not be verified.' + #13#10 + Diagnostics(LogPath);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Folder, LogPath: String;
begin
  if CurStep = ssPostInstall then
  begin
    Folder := ExpandConstant('{app}\{#Payload}');
    LogPath := Folder + '\install.log';
    WizardForm.StatusLabel.Caption := 'Preparing and verifying the mod maps...';
    if not RunBackend(Folder, 'install', LogPath) then
      RaiseException('The mod installation failed.' + #13#10 + Diagnostics(LogPath));
  end;
end;

function InitializeUninstall(): Boolean;
var Code: Integer; Folder, LogPath: String;
begin
  Folder := ExpandConstant('{app}\{#Payload}');
  LogPath := ExpandConstant('{tmp}\Unatco-uninstall-check.log');
  Result := Exec(Folder + '\runtime\python.exe', '-I "' + Folder + '\install_portable.py" uninstall-check --target {#Target} --game "' +
    ExpandConstant('{app}') + '" --log "' + LogPath + '"', Folder, SW_HIDE, ewWaitUntilTerminated, Code);
  Result := Result and (Code = 0);
  if not Result then MsgBox(Diagnostics(LogPath), mbError, MB_OK);
end;
