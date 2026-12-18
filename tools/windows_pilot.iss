[Setup]
AppId={{09F308A1-0448-4C25-955D-46372A979D94}
AppName=DraftCompass
AppVersion={#PilotVersion}
AppPublisher=DraftCompass
DefaultDirName={localappdata}\Programs\DraftCompass
DefaultGroupName=DraftCompass
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
OutputBaseFilename=DraftCompass-{#PilotVersion}-Windows-x64-Setup
SetupLogging=yes
UninstallLogging=yes
#ifdef SignPilot
SignTool=artifactSigning
SignedUninstaller=yes
#endif

[Files]
Source: "{#PayloadPath}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\DraftCompass"; Filename: "{app}\DraftCompass.exe"; WorkingDir: "{app}"
