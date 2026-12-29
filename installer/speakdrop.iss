#define MyAppName "SpeakDrop"
#define MyAppVersion "1.0.0"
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
Compression=lzma2/normal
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
WelcomeLabel2=Fast, private, local speech-to-text dictation for Windows.%n%nThis wizard installs {#MyAppName} {#MyAppVersion} with the bilingual Persian + English (en-fa) speech model included so it works offline immediately.%n%nClick Next to continue.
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
Source: "..\models\en-fa.tzf.gz"; DestDir: "{app}\models"; Flags: ignoreversion
Source: "..\models\silero_vad.onnx.gz"; DestDir: "{app}\models"; Flags: ignoreversion
Source: "..\models\tinylid.bin.gz"; DestDir: "{app}\models"; Flags: ignoreversion
Source: "..\models\tinypar.tpar.gz"; DestDir: "{app}\models"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\docs\assets\speakdrop.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\docs\assets\speakdrop.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SpeakDrop"; ValueData: """{app}\{#MyAppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
