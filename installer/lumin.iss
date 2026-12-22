; ============================================================
; LUMIN AI Agent - Inno Setup Script
; ============================================================
; Builds standalone Windows installer for LUMIN Local AI Agent

#define MyAppName "LUMIN"
#define MyAppVersion "1.1.1"
#define MyAppPublisher "LUMIN AI Project"
#define MyAppURL "https://github.com/Montyscripts/Project-Lumin"
; Primary launch target (Lumin.exe is the preferred production entry point, created from start_app.bat via Bat-to-Exe or equivalent)
#define MyAppExeName "Lumin.exe"
#define MyAppIcon "icon.ico"

[Setup]
AppId={{D37E84B2-1B59-4F58-9A2E-8E5A0B1A7C20}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\LUMIN
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist_installer
OutputBaseFilename=LUMIN_Setup_v1.1.0
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\public\favicon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
DisableProgramGroupPage=auto

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove any web page built by an older install before laying down the
; shipped one. Without this, upgrades kept serving the first page the
; machine ever built, no matter how new the rest of the install was.
Type: filesandordirs; Name: "{app}\dist"

[Files]
; ---- Shipped Web Page (prebuilt, exact tested bundle) ----
Source: "..\dist\*"; DestDir: "{app}\dist"; Flags: ignoreversion recursesubdirs createallsubdirs
; ---- Primary Executable & Core Startup Scripts ----
Source: "..\Lumin.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start_app.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start_app_debug.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start_agent.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\stop_app.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\install_windows.bat"; DestDir: "{app}"; Flags: ignoreversion

; ---- Root Configuration & Runtime Files ----
Source: "..\agent.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\server.js"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\package.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\package-lock.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\tsconfig.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\vite.config.ts"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\index.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\metadata.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\agent_config.example.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CONNECTORS.md"; DestDir: "{app}"; Flags: ignoreversion
; connectors.json and external_mcp_servers.json are user state: the app
; rewrites both at runtime (connector toggles, MCP server edits). Ship the
; defaults only when the file does not exist yet, so an upgrade never
; clobbers the user's copies.
Source: "..\connectors.json"; DestDir: "{app}"; Flags: ignoreversion onlyifdoesntexist
Source: "..\external_mcp_servers.json"; DestDir: "{app}"; Flags: ignoreversion onlyifdoesntexist
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\icon.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "icon.ico"; DestDir: "{app}\installer"; Flags: ignoreversion

; ---- Application Subsystems & Source Modules ----
Source: "..\server\*"; DestDir: "{app}\server"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.test.js"
Source: "..\src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\core\*"; DestDir: "{app}\core"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\llm\*"; DestDir: "{app}\llm"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\tools\*"; DestDir: "{app}\tools"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\connectors\*"; DestDir: "{app}\connectors"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\memory\*"; DestDir: "{app}\memory"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\audio\*"; DestDir: "{app}\audio"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
; ---- User Identity & Context (defaults only; never overwrite) ----
; lumin_context holds the user's identity files (IDENTITY.md, USER.md,
; MEMORY.md, RULES.md, SKILLS). The user edits these and the app appends
; to them at runtime. Ship the defaults only where a file does not exist
; yet: a fresh install gets the full set, an upgrade leaves every existing
; file byte-untouched.
Source: "..\lumin_context\*"; DestDir: "{app}\lumin_context"; Flags: ignoreversion onlyifdoesntexist recursesubdirs createallsubdirs
Source: "..\public\*"; DestDir: "{app}\public"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".aistudio*"
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\utils\*"; DestDir: "{app}\utils"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__*,*.pyc"
Source: "..\installer\*"; DestDir: "{app}\installer"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.iss"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppIcon}"; Comment: "Launch LUMIN Local AI Agent"
Name: "{group}\{#MyAppName} (Debug Mode)"; Filename: "{app}\start_app_debug.bat"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppIcon}"; Comment: "Launch LUMIN in Foreground Debug Mode"
Name: "{group}\{#MyAppName} (CLI Agent)"; Filename: "{app}\start_agent.bat"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppIcon}"; Comment: "Launch LUMIN CLI Interactive Agent"
Name: "{group}\Stop LUMIN Services"; Filename: "{app}\stop_app.bat"; WorkingDir: "{app}"; Comment: "Terminate LUMIN Background Services"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppIcon}"; Tasks: desktopicon; Comment: "Launch LUMIN Local AI Agent"

[Run]
; Run automated post-installation environment setup silently
Filename: "{app}\installer\post_install.bat"; StatusMsg: "Configuring LUMIN environment (Python venv + frontend packages)..."; Flags: runhidden waituntilterminated
; Offer to launch LUMIN upon completion
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
