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

#include UpgradePlan

#ifdef InterruptUpgradeFixture
[Dirs]
Name: "{app}"; BeforeInstall: StopUpgradeFixture
#endif

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{09F308A1-0448-4C25-955D-46372A979D94}_is1';
  DirectoryAttribute = $10;
  ReparseAttribute = $400;
var
  ApprovedUpgrade: Boolean;

function GetFileAttributes(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

procedure CheckPath(Path: String; IsDirectory: Boolean);
var
  Attributes, LastError: LongWord;
begin
  Attributes := GetFileAttributes(Path);
  if Attributes = $FFFFFFFF then begin
    LastError := DLLGetLastError;
    if (LastError <> 2) and (LastError <> 3) then
      RaiseException('Setup could not verify the upgrade path: ' + Path);
  end else if ((Attributes and ReparseAttribute) <> 0) or
    (((Attributes and DirectoryAttribute) <> 0) <> IsDirectory) then
    RaiseException('Setup refused an unexpected upgrade path: ' + Path);
end;

procedure CheckOwnedPath(RelativePath: String; IsDirectory: Boolean);
var
  CurrentPath, ParentPath, Segment: String;
  Separator: Integer;
begin
  CurrentPath := ExpandConstant('{localappdata}');
  ParentPath := CurrentPath;
  repeat
    CheckPath(ParentPath, True);
    Segment := ParentPath;
    ParentPath := ExtractFileDir(ParentPath);
  until (ParentPath = Segment) or (ParentPath = '');
  CurrentPath := CurrentPath + '\Programs';
  CheckPath(CurrentPath, True);
  CurrentPath := CurrentPath + '\DraftCompass';
  CheckPath(CurrentPath, True);
  Separator := Pos('\', RelativePath);
  while Separator > 0 do begin
    Segment := Copy(RelativePath, 1, Separator - 1);
    CurrentPath := CurrentPath + '\' + Segment;
    CheckPath(CurrentPath, True);
    Delete(RelativePath, 1, Separator);
    Separator := Pos('\', RelativePath);
  end;
  CheckPath(CurrentPath + '\' + RelativePath, IsDirectory);
end;

procedure CheckOwnedFile(RelativePath: String);
begin
  CheckOwnedPath(RelativePath, False);
end;

#include UpgradePathChecks

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  InstalledVersion, InstalledPath, ManagedPath: String;
begin
  Result := '';
  ApprovedUpgrade := False;
  ManagedPath := ExpandConstant('{localappdata}\Programs\DraftCompass');
  if CompareText(WizardDirValue, ManagedPath) <> 0 then begin
    Result := 'Install DraftCompass in its standard Windows location.';
    Exit;
  end;
  if not RegKeyExists(HKCU, UninstallKey) then
    Exit;
  if ('{#PriorManagedVersion}' = '') or
    not RegQueryStringValue(HKCU, UninstallKey, 'DisplayVersion', InstalledVersion) or
    (InstalledVersion <> '{#PriorManagedVersion}') or
    not RegQueryStringValue(HKCU, UninstallKey, 'InstallLocation', InstalledPath) or
    (CompareText(RemoveBackslashUnlessRoot(InstalledPath), ManagedPath) <> 0) then begin
    Result := 'Uninstall the existing DraftCompass version before running this Setup. Keep your workspace and data packs.';
    Exit;
  end;
  try
    CheckRemovalPaths;
    ApprovedUpgrade := True;
  except
    Result := GetExceptionMessage;
  end;
end;

function RemoveOwnedFile(RelativePath: String): Boolean;
begin
  Result := ApprovedUpgrade;
  if Result then
    CheckOwnedFile(RelativePath);
end;

function RemoveEmptyDirectory(RelativePath: String): Boolean;
begin
  Result := ApprovedUpgrade;
  if Result then
    CheckOwnedPath(RelativePath, True);
end;

procedure VerifyOwnedFileRemoved(RelativePath: String);
var
  Path: String;
begin
  Path := AddBackslash(WizardDirValue) + RelativePath;
  CheckPath(Path, False);
  if FileExists(Path) then
    RaiseException('Setup could not remove an obsolete program file: ' + Path);
end;

#ifdef InterruptUpgradeFixture
procedure ExitFixture(ExitCode: Integer);
  external 'ExitProcess@kernel32.dll stdcall';

procedure StopUpgradeFixture;
begin
  { Inno processes InstallDelete before Dirs and Files. Simulate a killed Setup here. }
  ExitFixture(73);
end;
#endif
