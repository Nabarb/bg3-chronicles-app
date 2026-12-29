; BG3 Chronicles installer (M1-20), Inno Setup 6.
;
; Per-user install, no administrator rights: the app goes to %LOCALAPPDATA%\Programs\BG3 Chronicles,
; the uninstall entry to HKCU. Uninstalling removes only what was installed: the configuration
; (%APPDATA%\BG3Chronicles), the lookup cache (%LOCALAPPDATA%\BG3Chronicles) and the campaign folders
; chosen by the user are kept.
;
; Built by packaging/build.py --installer, or by hand:
;   ISCC /DAppVersion=0.0.1 /DSourceDir=..\build\app\dist\BG3Chronicles packaging\installer.iss

#define AppName "BG3 Chronicles"
#define AppExe "BG3Chronicles.exe"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\build\app\dist\BG3Chronicles"
#endif

[Setup]
; The AppId identifies the app for upgrades and uninstall: never change it.
AppId={{309FAC9F-9E22-436B-825B-C4530BB590E4}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=BG3 Chronicles contributors
AppPublisherURL=https://github.com/Nabarb/bg3-chronicles-app
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
OutputDir=..\build\installer
OutputBaseFilename=BG3Chronicles-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\src\bg3chronicles\assets\bg3chronicles.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
; force: the MCP server (M4-13) has no window to close politely, and holds the files
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=auto
LicenseFile=..\LICENSE

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[CustomMessages]
en.NoWebView2=BG3 Chronicles needs the Microsoft Edge WebView2 Runtime, which was not found on this PC. Setup will continue: install the runtime from https://go.microsoft.com/fwlink/p/?LinkId=2124703 before opening the app.
it.NoWebView2=BG3 Chronicles richiede Microsoft Edge WebView2 Runtime, che non è stato trovato su questo PC. L'installazione prosegue: installa il runtime da https://go.microsoft.com/fwlink/p/?LinkId=2124703 prima di aprire l'app.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; An upgrade replaces the bundled runtime: files of an older build must not linger.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2(): Boolean;
var
  Version: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKLM, WebView2Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, WebView2Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not HasWebView2() then
    SuppressibleMsgBox(CustomMessage('NoWebView2'), mbInformation, MB_OK, IDOK);
end;
