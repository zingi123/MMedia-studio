; Inno Setup 6.  Compile:  iscc packaging\installer.iss /DAppVersion=1.0.0 /DEdition=lite
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef Edition
  #define Edition "lite"
#endif
#if Edition == "full"
  #define Suffix "_full"
#else
  #define Suffix ""
#endif
[Setup]
AppId={{6F5B7C2E-3A52-4C1B-9B0E-5D1A2E7F4C01}
AppName=MediaStudio
AppVersion={#AppVersion}
AppPublisher=MediaStudio
; per-user install: no administrator needed, so the silent auto-update works without a prompt
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\MediaStudio
DefaultGroupName=MediaStudio
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=MediaStudio_Setup_{#AppVersion}{#Suffix}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=yes
UninstallDisplayName=MediaStudio
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; Flags: unchecked
[Files]
Source: "..\dist\MediaStudio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "update.json"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
[Icons]
Name: "{group}\MediaStudio"; Filename: "{app}\MediaStudio.exe"
Name: "{autodesktop}\MediaStudio"; Filename: "{app}\MediaStudio.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\MediaStudio.exe"; Description: "Start MediaStudio"; Flags: nowait postinstall skipifsilent
; after the automatic (silent) update the new version starts by itself
Filename: "{app}\MediaStudio.exe"; Flags: nowait; Check: WizardSilent

[Code]
// the app is windowless: make sure the old copy is gone before files are replaced (it also exits itself when it launches this installer)
function PrepareToInstall(var NeedsRestart: Boolean): String;
var R: Integer; N: Integer;
begin
  for N := 1 to 3 do
  begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM MediaStudio.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
    Sleep(700);
  end;
  Result := '';
end;
