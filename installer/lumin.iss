; ============================================================
; LUMIN AI Agent - Inno Setup Script
; ============================================================
; Builds standalone Windows installer for LUMIN Local AI Agent

#define MyAppName "LUMIN"
#define MyAppVersion "1.2.33"
#define MyAppPublisher "LUMIN AI Project"
#define MyAppURL "https://github.com/Montyscripts/Project-Lumin"
; Primary launch target: start_app.bat, which ships in the repo.
; (An earlier revision launched a prebuilt Lumin.exe — but that file
; is gitignored and existed only on the author's machine, so a fresh
; clone could never build this installer. The installed result is the
; same: the shortcuts launch start_app.bat, which starts the server
; and opens the UI. See installer\build_installer.bat.)
#define MyAppExeName "start_app.bat"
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
OutputBaseFilename=LUMIN_Setup_v{#MyAppVersion}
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
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Remove any web page built by an older install before laying down the
; shipped one. Without this, upgrades kept serving the first page the
; machine ever built, no matter how new the rest of the install was.
Type: filesandordirs; Name: "{app}\dist"

[Files]
; ---- Shipped Web Page (prebuilt, exact tested bundle) ----
Source: "..\dist\*"; DestDir: "{app}\dist"; Flags: ignoreversion recursesubdirs createallsubdirs
; ---- Primary Launcher & Core Startup Scripts ----
; start_app.bat is the launcher (see MyAppExeName above). Everything
; packaged below exists in the repo or is built by the documented
; fresh-clone build (installer\build_installer.bat).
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
; NOTE: installer\icon.ico ships via the "..\installer\*" wildcard entry
; below (DestDir {app}\installer) - do not add a separate entry for it.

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

[Code]
{ Prerequisite gate (Dec 27, 2026 deep audit): Ollama and the
  Microsoft Visual C++ runtime used to be absent from every prereq
  check, so an install on a machine without them "succeeded" and the
  app then failed in ways that blamed Offline Mode. They are now
  checked BEFORE anything is installed, with the plain next step for
  each. Python and Node keep their existing post-install marker flow
  in post_install.bat. }
function OllamaPresent(): Boolean;
var
  ResultCode: Integer;
begin
  Result :=
    FileExists(ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe')) or
    FileExists(ExpandConstant('{commonpf}\Ollama\ollama.exe')) or
    FileExists(ExpandConstant('{userpf}\Ollama\ollama.exe'));
  if not Result then
    Result := Exec('cmd.exe', '/C where ollama', '', SW_HIDE,
                   ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function VcRuntimePresent(): Boolean;
begin
  { The VC++ 2015+ x64 runtime: its DLLs land in the system folder.
    numpy / PyAudio wheels will not import without them. }
  Result :=
    FileExists(ExpandConstant('{sys}\vcruntime140.dll')) and
    FileExists(ExpandConstant('{sys}\msvcp140.dll'));
end;

function InitializeSetup(): Boolean;
var
  Missing: String;
begin
  Missing := '';
  if not OllamaPresent() then
    Missing := Missing +
      '- Ollama is not installed. LUMIN''s local AI models cannot ' +
      'run without it.' + #13#10 +
      '  Plain fix: install Ollama from https://ollama.com, then ' +
      'run this installer again.' + #13#10#13#10;
  if not VcRuntimePresent() then
    Missing := Missing +
      '- The Microsoft Visual C++ Redistributable (x64) is not ' +
      'installed. Some LUMIN components cannot load without it.' + #13#10 +
      '  Plain fix: install "Microsoft Visual C++ Redistributable ' +
      '(x64)" from Microsoft (aka.ms/vs/17/release/vc_redist.x64.exe), ' +
      'then run this installer again.' + #13#10#13#10;
  if Missing <> '' then
  begin
    MsgBox('LUMIN cannot be installed yet - a requirement is ' +
           'missing:' + #13#10#13#10 + Missing +
           'Nothing was installed. Install the item above and run ' +
           'this setup again.', mbError, MB_OK);
    Result := False;
  end
  else
    Result := True;
end;

{ post_install.bat leaves a marker file in the app folder when setup
  could not finish: FATAL_PYTHON (no supported Python / venv failed) or
  PREREQUISITES_REQUIRED.txt (something else is missing). The markers are
  written during the install phase, before the Finished page is shown.
  Without this check, the wizard would report success and offer to launch
  LUMIN even though the app cannot start yet. When a marker is present,
  replace the Finished page text with plain-language next steps and
  untick the Launch LUMIN checkbox so Finish does not bounce the user
  into an app that cannot run. The success path is untouched.
  NOTE: keep braces out of this comment - Inno treats them as the
  comment delimiters, so a constant written here would end it early. }
procedure CurPageChanged(CurPageID: Integer);
var
  PrereqMissing: Boolean;
begin
  if CurPageID = wpFinished then
  begin
    PrereqMissing :=
      FileExists(ExpandConstant('{app}\FATAL_PYTHON')) or
      FileExists(ExpandConstant('{app}\FATAL_OLLAMA')) or
      FileExists(ExpandConstant('{app}\FATAL_VCRUNTIME')) or
      FileExists(ExpandConstant('{app}\PREREQUISITES_REQUIRED.txt'));
    if PrereqMissing then
    begin
      WizardForm.FinishedLabel.Caption :=
        'LUMIN is installed, but it cannot start yet - a requirement ' +
        'is missing (LUMIN needs Python 3.11-3.13, Node.js 20+, and ' +
        'Ollama).' + #13#10#13#10 +
        'Nothing is broken. The file PREREQUISITES_REQUIRED.txt in ' +
        'the LUMIN folder lists exactly what is missing. Install that, ' +
        'then launch LUMIN from the Start Menu or the desktop ' +
        'shortcut - the launcher checks again and tells you in plain ' +
        'language if anything is still missing.';
      WizardForm.FinishedLabel.Height := ScaleY(170);
      WizardForm.RunList.Top :=
        WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(10);
      if WizardForm.RunList.Items.Count > 0 then
        WizardForm.RunList.Checked[0] := False;
    end;
  end;
end;
