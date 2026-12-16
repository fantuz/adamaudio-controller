; Compiled by windows.ps1 with Inno Setup 6.3 or newer.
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
