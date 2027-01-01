; Compiled by windows.ps1 with Inno Setup 6.3 or newer.
#define ControllerKey "Software\fantuz\ADAM Controller"

[Setup]
AppId=io.github.fantuz.adamcontroller
AppName=ADAM Controller
AppVersion={#AppRelease}
VersionInfoVersion={#AppRelease}.0
AppPublisher=fantuz
AppPublisherURL=https://github.com/fantuz/adamaudio-controller
AppSupportURL=https://github.com/fantuz/adamaudio-controller/issues
AppUpdatesURL=https://github.com/fantuz/adamaudio-controller/releases
PrivilegesRequired=lowest
ArchitecturesAllowed={#TargetArch}
ArchitecturesInstallIn64BitMode={#TargetArch}
DefaultDirName={localappdata}\Programs\ADAM Controller
DefaultGroupName=ADAM Controller
DisableProgramGroupPage=yes
AllowNoIcons=yes
UninstallDisplayIcon={app}\ADAM Controller.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir={#OutputFolder}
OutputBaseFilename={#ArchiveName}-setup

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
#include "{#UpgradeDeleteInclude}"

[Icons]
Name: "{group}\ADAM Controller"; Filename: "{app}\ADAM Controller.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\ADAM Controller"; Filename: "{app}\ADAM Controller.exe"; WorkingDir: "{app}"; Tasks: desktopicon

; Only the startup preference is installed. Leave user settings intact on uninstall.
[Registry]
Root: HKCU; Subkey: "{#ControllerKey}"; ValueType: dword; ValueName: "demoEnabled"; ValueData: "1"; Check: DemoSelected
Root: HKCU; Subkey: "{#ControllerKey}"; ValueType: dword; ValueName: "demoEnabled"; ValueData: "0"; Check: not DemoSelected

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\io.github.fantuz.adamcontroller_is1';
  FileAttributeDirectory = $10;
  FileAttributeReparsePoint = $400;
  InvalidFileAttributes = $FFFFFFFF;

var
  DemoPage: TInputOptionWizardPage;
  CleanupV391Enabled: Boolean;

function GetFileAttributesW(FileName: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

#include "{#UpgradeCodeInclude}"

function CanonicalPath(const Path: String): String;
begin
  Result := RemoveBackslashUnlessRoot(ExpandFileName(Path));
end;

function IsLocalAbsolutePath(const Path: String): Boolean;
begin
  Result := (Length(Path) >= 3) and (Path[2] = ':') and
    ((Path[3] = '\') or (Path[3] = '/'));
end;

function IsPlainExistingPath(const Path: String; ExpectDirectory: Boolean): Boolean;
var
  Attributes: Cardinal;
  IsDirectory: Boolean;
begin
  Result := False;
  Attributes := GetFileAttributesW(Path);
  if (Attributes = InvalidFileAttributes) or
     ((Attributes and FileAttributeReparsePoint) <> 0) then
    Exit;
  IsDirectory := (Attributes and FileAttributeDirectory) <> 0;
  Result := IsDirectory = ExpectDirectory;
end;

function HasOnlyPlainAncestors(const Path: String): Boolean;
var
  CurrentPath: String;
  ParentPath: String;
begin
  Result := False;
  CurrentPath := CanonicalPath(Path);
  if not IsLocalAbsolutePath(CurrentPath) then
    Exit;
  while True do
  begin
    if not IsPlainExistingPath(CurrentPath, DirExists(CurrentPath)) then
      Exit;
    ParentPath := CanonicalPath(ExtractFileDir(CurrentPath));
    if (ParentPath = '') or (CompareText(ParentPath, CurrentPath) = 0) then
      Break;
    CurrentPath := ParentPath;
  end;
  Result := True;
end;

function ExactRegisteredUninstaller(const Value, ExpectedPath: String): Boolean;
var
  Candidate: String;
begin
  Result := False;
  Candidate := Trim(Value);
  if (Length(Candidate) < 3) or (Candidate[1] <> '"') or
     (Candidate[Length(Candidate)] <> '"') then
    Exit;
  Candidate := Copy(Candidate, 2, Length(Candidate) - 2);
  Result := CompareText(CanonicalPath(Candidate), CanonicalPath(ExpectedPath)) = 0;
end;

function ValidateRegisteredInstall(const AppRoot, DisplayVersion: String): String;
var
  RegisteredRoot: String;
  UninstallCommand: String;
  ExpectedUninstaller: String;
begin
  Result := '';
  if not RegQueryStringValue(HKCU, UninstallKey, 'InstallLocation', RegisteredRoot) or
     not RegQueryStringValue(HKCU, UninstallKey, 'UninstallString', UninstallCommand) then
  begin
    Result := 'The existing ADAM Controller registration is incomplete.';
    Exit;
  end;
  if CompareText(CanonicalPath(RegisteredRoot), AppRoot) <> 0 then
  begin
    Result := 'The existing ADAM Controller installation folder does not match this upgrade.';
    Exit;
  end;
  ExpectedUninstaller := AddBackslash(AppRoot) + 'unins000.exe';
  if not ExactRegisteredUninstaller(UninstallCommand, ExpectedUninstaller) or
     not IsPlainExistingPath(ExpectedUninstaller, False) then
  begin
    Result := 'The existing ADAM Controller uninstaller does not match this upgrade.';
    Exit;
  end;
  if not HasOnlyPlainAncestors(AppRoot) or
     not HasOnlyPlainAncestors(ExpectedUninstaller) then
    Result := 'The existing ADAM Controller path contains an unsupported link.';
end;

function SafeV391RelativePath(const RelativePath: String): Boolean;
begin
  Result := (Length(RelativePath) > Length('_internal\')) and
    (CompareText(Copy(RelativePath, 1, Length('_internal\')), '_internal\') = 0) and
    (Pos('/', RelativePath) = 0) and (Pos(':', RelativePath) = 0) and
    (Pos('..', RelativePath) = 0) and (Pos('\\', RelativePath) = 0);
end;

function ValidateV391File(const AppRoot, RecordValue: String): String;
var
  FirstSeparator: Integer;
  SecondSeparator: Integer;
  RelativePath: String;
  Remaining: String;
  ExpectedSizeText: String;
  ExpectedHash: String;
  TargetPath: String;
  ExpectedTarget: String;
  ActualSize: Int64;
  ExpectedSize: Int64;
begin
  Result := '';
  FirstSeparator := Pos('|', RecordValue);
  if FirstSeparator = 0 then
  begin
    Result := 'An internal upgrade record is invalid.';
    Exit;
  end;
  RelativePath := Copy(RecordValue, 1, FirstSeparator - 1);
  Remaining := Copy(RecordValue, FirstSeparator + 1, Length(RecordValue));
  SecondSeparator := Pos('|', Remaining);
  if SecondSeparator = 0 then
  begin
    Result := 'An internal upgrade record is invalid.';
    Exit;
  end;
  ExpectedSizeText := Copy(Remaining, 1, SecondSeparator - 1);
  ExpectedHash := Copy(Remaining, SecondSeparator + 1, Length(Remaining));
  if not SafeV391RelativePath(RelativePath) or (Length(ExpectedHash) <> 64) then
  begin
    Result := 'An internal upgrade record is unsafe.';
    Exit;
  end;
  ExpectedSize := StrToInt64Def(ExpectedSizeText, -1);
  if ExpectedSize < 0 then
  begin
    Result := 'An internal upgrade record has an invalid size.';
    Exit;
  end;
  ExpectedTarget := AddBackslash(AppRoot) + RelativePath;
  TargetPath := CanonicalPath(ExpectedTarget);
  if CompareText(TargetPath, ExpectedTarget) <> 0 then
  begin
    Result := 'An obsolete runtime path escapes the installation folder.';
    Exit;
  end;
  if not IsPlainExistingPath(TargetPath, False) or
     not HasOnlyPlainAncestors(TargetPath) then
  begin
    Result := 'An obsolete runtime file is missing or linked.';
    Exit;
  end;
  if not FileSize64(TargetPath, ActualSize) or (ActualSize <> ExpectedSize) then
  begin
    Result := 'An obsolete runtime file has changed size.';
    Exit;
  end;
  if CompareText(GetSHA256OfFile(TargetPath), ExpectedHash) <> 0 then
    Result := 'An obsolete runtime file does not match the reviewed release.';
end;

function ValidateV391Upgrade(const AppRoot: String): String;
var
  InventoryPath: String;
  Files: TStringList;
  Index: Integer;
begin
  Result := '';
  InventoryPath := AddBackslash(AppRoot) + 'installation.json';
  if not IsPlainExistingPath(InventoryPath, False) or
     not HasOnlyPlainAncestors(InventoryPath) or
     (CompareText(GetSHA256OfFile(InventoryPath), V391ExpectedManifestSHA256) <> 0) then
  begin
    Result := 'The installed v3.9.1 inventory does not match the public release.';
    Exit;
  end;
  Files := TStringList.Create;
  try
    PopulateV391ObsoleteFiles(Files);
    if (Files.Count < 1) or (Files.Count > 128) then
    begin
      Result := 'The reviewed upgrade file list is invalid.';
      Exit;
    end;
    for Index := 0 to Files.Count - 1 do
    begin
      Result := ValidateV391File(AppRoot, Files[Index]);
      if Result <> '' then
        Exit;
    end;
  finally
    Files.Free;
  end;
end;

function CleanupV391: Boolean;
begin
  Result := CleanupV391Enabled;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  AppRoot: String;
  DisplayVersion: String;
begin
  Result := '';
  CleanupV391Enabled := False;
  try
    AppRoot := CanonicalPath(ExpandConstant('{app}'));
    if not IsLocalAbsolutePath(AppRoot) then
    begin
      Result := 'ADAM Controller requires a local installation folder.';
      Exit;
    end;
    if not RegKeyExists(HKCU, UninstallKey) then
      Exit;
    if not RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion', DisplayVersion) then
    begin
      Result := 'The existing ADAM Controller version cannot be verified.';
      Exit;
    end;
    Result := ValidateRegisteredInstall(AppRoot, DisplayVersion);
    if Result <> '' then
      Exit;
    if DisplayVersion = '3.9.1' then
    begin
      Result := ValidateV391Upgrade(AppRoot);
      if Result = '' then
        CleanupV391Enabled := True;
    end
    else if (DisplayVersion <> '4.2.5') and (DisplayVersion <> '{#AppRelease}') then
      Result := 'This installer cannot safely upgrade the registered ADAM Controller version.';
  except
    CleanupV391Enabled := False;
    Log('ADAM Controller upgrade preflight raised an exception and failed closed.');
    Result := 'The existing ADAM Controller installation could not be safely verified.';
  end;
end;

procedure InitializeWizard;
var
  Previous: Cardinal;
begin
  { Use the current app preference on upgrade or repair. Inno's previous task
    list could otherwise undo a later change in Settings. }
  if (not RegQueryDWordValue(HKCU, '{#ControllerKey}', 'demoEnabled', Previous)) or
     (Previous <> 1) then
    Previous := 0;
  DemoPage := CreateInputOptionPage(wpSelectTasks,
    'Startup mode', 'How should ADAM Controller start?',
    'Leave this off to start disconnected. Enable Demo to explore simulated monitors ' +
    'without connecting to speakers. You can change this later in Settings.',
    False, False);
  DemoPage.Add('Enable Demo mode with simulated monitors');
  DemoPage.Values[0] := ExpandConstant('{param:DEMO|' + IntToStr(Previous) + '}') = '1';
end;

function DemoSelected: Boolean;
begin
  Result := DemoPage.Values[0];
end;
