; Inno Setup script for SprachEmpfänger. Build with build.ps1, or:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\SE.iss
;
; Per-user install into %LOCALAPPDATA%\Programs: PrivilegesRequired=lowest means Windows
; never shows a UAC prompt, which is the single biggest "is this safe?" moment for a
; non-technical user. The trade-off is that the app is installed for this user only,
; which is what we want anyway.

#define AppName "SprachEmpfänger"
; Folders and registry keys stay ASCII - the umlaut is for people, not for paths.
#define AppDir "SprachEmpfaenger"
#define VersionFile FileOpen(AddBackslash(SourcePath) + "..\VERSION")
#define AppVersion Trim(FileRead(VersionFile))
#expr FileClose(VersionFile)
#define AppPublisher "SprachEmpfänger"
#define AppExe "SE.exe"

[Setup]
AppId={{8F3C21D4-6B4E-4C7A-9E2D-5A1B7C0F9E42}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppDir}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=SE-Setup
SetupIconFile=..\assets\se.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; The bundle is a few hundred MB of CTranslate2 and onnxruntime binaries.
DiskSpanning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "SprachEmpfänger mit Windows starten"; GroupDescription: "Automatisch starten:"; Flags: unchecked

[Files]
; The whole onedir bundle. settings.json is excluded on purpose: the developer's copy
; holds a personal microphone name and vocabulary, and shipping it would also
; overwrite the user's own settings on every upgrade.
Source: "..\dist\SE\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "settings.json,se.log"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: startup

[Run]
; Ticked by default. SprachEmpfänger is a tray app: with autostart off, this is the only thing
; that gets it running on the day it is installed.
Filename: "{app}\{#AppExe}"; Description: "SprachEmpfänger jetzt starten"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Stop the running instance, or the uninstaller cannot delete its own files. taskkill
; exits non-zero when nothing is running, which is the normal case - hence the cmd /c
; wrapper swallowing the exit code, so the uninstaller does not report a failure.
Filename: "{cmd}"; Parameters: "/c taskkill /f /im ""{#AppExe}"" >nul 2>&1 & exit /b 0"; Flags: runhidden; RunOnceId: "StopSE"

[Code]
// Settings and the downloaded Whisper models live in %LOCALAPPDATA%\SprachEmpfaenger, outside
// {app}, so the uninstaller would otherwise leave several hundred MB behind. Ask,
// rather than delete silently: someone reinstalling does not want to download it again.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\SprachEmpfaenger');
    if DirExists(DataDir) then
    begin
      // SuppressibleMsgBox, not MsgBox: a plain MsgBox from [Code] ignores
      // /SUPPRESSMSGBOXES and leaves an unattended uninstall hanging on a dialog
      // nobody can see. Suppressed, it answers IDNO and keeps the models, which is the
      // safe default - deleting several hundred MB should need someone to say yes.
      if SuppressibleMsgBox('Sollen auch die heruntergeladenen Sprachmodelle und deine '
                + 'Einstellungen gelöscht werden?' + #13#10#13#10
                + 'Das gibt mehrere hundert MB frei. Wenn du SprachEmpfaenger später wieder '
                + 'installierst, müssen die Modelle erneut heruntergeladen werden.',
                mbConfirmation, MB_YESNO, IDNO) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
