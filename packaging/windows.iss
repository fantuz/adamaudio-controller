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

[Icons]
Name: "{group}\ADAM Controller"; Filename: "{app}\ADAM Controller.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\ADAM Controller"; Filename: "{app}\ADAM Controller.exe"; WorkingDir: "{app}"; Tasks: desktopicon

; Only the startup preference is installed. Leave user settings intact on uninstall.
[Registry]
Root: HKCU; Subkey: "{#ControllerKey}"; ValueType: dword; ValueName: "demoEnabled"; ValueData: "1"; Check: DemoSelected
Root: HKCU; Subkey: "{#ControllerKey}"; ValueType: dword; ValueName: "demoEnabled"; ValueData: "0"; Check: not DemoSelected

[Code]
var
  DemoPage: TInputOptionWizardPage;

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
