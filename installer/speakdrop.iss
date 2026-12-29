#define MyAppName "SpeakDrop"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppPublisher "yahaiz"
#define MyAppURL "https://github.com/yahaiz/speakdrop"
#define MyAppExeName "SpeakDrop.exe"

[Setup]
AppId={{8F6E2A3B-5C14-4D9E-9A77-2D4B81C3E901}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=SpeakDrop-Setup-{#MyAppVersion}
SetupIconFile=..\docs\assets\speakdrop.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=wizard_side.bmp
WizardSmallImageFile=wizard_small.bmp
WizardImageStretch=yes
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel1=Welcome to {#MyAppName}
WelcomeLabel2=Fast, private, local speech-to-text dictation for Windows.%n%nThis lightweight installer uses Windows Edge WebView2 and downloads the speech model on first launch so updates and installs stay fast.%n%nClick Next to continue.
FinishedHeadingLabel=SpeakDrop is ready
FinishedLabel=SpeakDrop has been installed on your computer. Press Ctrl+Space anywhere to start dictating.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "Launch SpeakDrop silently in the system tray at Windows sign-in"; GroupDescription: "Startup options:"

[Files]
Source: "..\dist\SpeakDrop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\web\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\assets\speakdrop-logo.png"; DestDir: "{app}\docs\assets"; Flags: ignoreversion
Source: "..\docs\assets\speakdrop.ico"; DestDir: "{app}\docs\assets"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\docs\assets\speakdrop.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\docs\assets\speakdrop.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SpeakDrop"; ValueData: """{app}\{#MyAppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent

[Code]
function IsWebView2Installed(): Boolean;
var
  Ver: String;
begin
  Result :=
    RegQueryStringValue(HKLM64, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver) or
    RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver) or
    RegQueryStringValue(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver);
  if Result and ((Ver = '') or (Ver = '0.0.0.0')) then
    Result := False;
end;

function InitializeSetup(): Boolean;
var
  Resp: Integer;
  ErrorCode: Integer;
begin
  Result := True;
  if not IsWebView2Installed() then
  begin
    Resp := MsgBox(
      'Microsoft Edge WebView2 Runtime is required by SpeakDrop, but it was not detected on this PC.' + #13#10 + #13#10 +
      'Open the official Microsoft download page now?',
      mbConfirmation, MB_YESNO);
    if Resp = IDYES then
    begin
      ShellExec('open', 'https://go.microsoft.com/fwlink/p/?LinkId=2124703', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
    end;
    Result := False;
  end;
end;
